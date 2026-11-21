"""Use-emulating checks: use each tool the way eSim uses it, on tiny inputs of our own.

A probe asks a tool for its version; a check makes it do its job:

  ngspice     batch-simulate an RC low-pass, write v(out) with wrdata, and
              compare it with the analytic step response (within 1%)
  codemodels  load ghdl.cm with ngspice's `codemodel` command from the
              resolved build's code-model dir, and load ivlng.so (the
              d_cosim adapter) with the dynamic loader
  ghdl        analyse an entity and elaborate it with `-Wl,stub.o`, linking a
              C object made by gcc, as NGHDL links ghdlserver.o
              (nghdl/src/model_generation.py:1221); mcode cannot do this
  verilator   verilate a 4-bit counter with eSim's NgVeri flags and build its
              archive with make (src/maker/ModelGeneration.py:2099-2160)
  icarus      compile a testbench with iverilog, run it with vvp under eSim's
              LD_LIBRARY_PATH, and load libvvp with the dynamic loader
  kicad       export a one-resistor schematic with
              `kicad-cli sch export netlist --format kicadxml`
              (src/kicadtoNgspice/KicadNetlister.py:285)
  python      the venv's PyQt6 imports (reuses what the probe already ran)

Leakage rule: inputs come only from src/esimtm/verify/data/, written for
esimtm. Nothing comes from eSim's Examples/ or from the oracle (eval/).
Each check runs in its own temporary directory, every command with a 30 s
timeout, through the runner.

Note what two library-level facts mean for the codemodels check: ngspice's
`codemodel` exits 0 even when a library cannot be loaded (the error is only
printed), so success is judged from the output; and ivlng.vpi cannot be
dlopen-ed on its own (it needs vvp's VPI symbols), so only ivlng.so is loaded.
"""

from __future__ import annotations

import math
import shutil
import signal
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from esimtm.classifier import State, ToolState, Verdict
from esimtm.hostfs import FakeFS, HostFS
from esimtm.probes import Observation
from esimtm.runner import FakeRunner, Result, Runner

DATA = Path(__file__).resolve().parent / "data"
TIMEOUT = 30.0
TAIL_LINES = 6
CM_ERRORS = ("couldn't be loaded", "Error opening code model", "internal error")


@dataclass(frozen=True)
class CheckResult:
    name: str
    tool: str
    ok: bool
    message: str
    seconds: float = 0.0
    command: tuple[str, ...] = ()
    rc: int | None = None
    tail: str = ""
    ran: bool = True  # False: the tool is not installed, so there was nothing to run


class CheckFailed(Exception):
    def __init__(self, message: str, result: Result | None = None):
        self.message, self.result = message, result
        super().__init__(message)


def _tail(text: str) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines[-TAIL_LINES:])


def _last_line(res: Result) -> str:
    """The most telling output line: the first that mentions an error, else the last."""
    lines = [ln.strip() for ln in res.output.splitlines() if ln.strip()]
    for line in lines:
        if "error" in line.lower():
            return line
    return lines[-1] if lines else f"rc {res.rc}"


def _failure(what: str, res: Result) -> str:
    if res.rc < 0:  # killed by a signal: a crash, not an error message
        try:
            name = signal.Signals(-res.rc).name
        except ValueError:
            name = f"signal {-res.rc}"
        hint = " (the file is damaged or truncated)" if name == "SIGBUS" else ""
        return f"{what} crashed with {name}{hint}"
    return f"{what} failed (rc {res.rc}): {_last_line(res)}"


class _Session:
    """One check's working directory and the commands it ran."""

    def __init__(self, runner: Runner | FakeRunner, workdir: Path):
        self.runner, self.workdir = runner, workdir
        self.last: Result | None = None

    def copy(self, *names: str) -> None:
        for name in names:
            shutil.copy(DATA / name, self.workdir / name)

    def run(self, argv: Sequence[str], what: str) -> Result:
        res = self.runner.run(list(argv), timeout=TIMEOUT, cwd=str(self.workdir))
        self.last = res
        if res.timed_out:
            raise CheckFailed(f"{what} timed out after {TIMEOUT:.0f} s", res)
        if not res.ok:
            raise CheckFailed(_failure(what, res), res)
        return res


def dlopen_command(path: str) -> tuple[str, ...]:
    """Load a shared library in a child Python (a crash there cannot hurt esimtm)."""
    return (sys.executable, "-c", "import ctypes, sys; ctypes.CDLL(sys.argv[1])", path)


# ---------------------------------------------------------------- the checks
def check_ngspice(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    ng = obs["ngspice-nghdl"].binary
    s.copy("rc_lowpass.cir")
    s.run([ng, "-b", "rc_lowpass.cir"], "ngspice batch run")
    try:
        rows = [line.split() for line in (s.workdir / "vout.txt").read_text().splitlines()]
        points = [(float(r[0]), float(r[1])) for r in rows if len(r) >= 2]
    except (OSError, ValueError):
        raise CheckFailed("ngspice ran but wrote no readable vout.txt (wrdata)", s.last) from None
    got = []
    for t in (1e-3, 2e-3):  # tau = R*C = 1 ms; step of 5 V
        expected = 5.0 * (1.0 - math.exp(-t / 1e-3))
        near = min(points, key=lambda p: abs(p[0] - t), default=None)
        if near is None or abs(near[0] - t) > 1e-5:
            raise CheckFailed(f"no v(out) sample near t = {t * 1e3:.0f} ms", s.last)
        if abs(near[1] - expected) > 0.01 * expected:
            raise CheckFailed(
                f"v(out) at {t * 1e3:.0f} ms is {near[1]:.4f} V, expected {expected:.4f} V"
                " (more than 1% off)",
                s.last,
            )
        got.append(f"{near[1]:.4f} V at {t * 1e3:.0f} ms")
    return "RC step response within 1%: " + ", ".join(got)


def check_codemodels(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    ng = obs["ngspice-nghdl"]
    cm_dir = ng.facts.get("code_model_dir")
    if not cm_dir:
        raise CheckFailed(f"no code-model directory next to {ng.realpath or ng.binary}")
    ghdl_cm = f"{cm_dir}/ghdl.cm"
    (s.workdir / "cm.cir").write_text(
        f"* esimtm verify: load ghdl.cm\n.control\ncodemodel {ghdl_cm}\nquit\n.endc\n.end\n"
    )
    res = s.run([ng.binary, "-b", "cm.cir"], "ngspice codemodel")
    bad = [ln.strip() for ln in res.output.splitlines() if any(e in ln for e in CM_ERRORS)]
    if bad:
        raise CheckFailed(f"ngspice could not load {ghdl_cm}: {bad[-1]}", res)
    ivlng = f"{cm_dir}/ivlng.so"
    if not fs.is_file(ivlng):
        raise CheckFailed(f"{ivlng} is missing (d_cosim needs it)")
    s.run(dlopen_command(ivlng), f"loading {ivlng}")
    return f"ghdl.cm loads in ngspice; ivlng.so loads ({cm_dir})"


def check_ghdl(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    ghdl = obs["ghdl"].binary
    gcc = obs["gcc"].binary if obs["gcc"].present else "gcc"
    s.copy("t.vhdl", "stub.c")
    s.run([ghdl, "-a", "t.vhdl"], "ghdl -a")
    s.run([gcc, "-c", "stub.c", "-o", "stub.o"], "gcc -c stub.c")
    try:
        s.run([ghdl, "-e", "-Wl,stub.o", "t"], "ghdl -e -Wl,stub.o")
    except CheckFailed as exc:
        if exc.result and "-Wl is not available" in exc.result.output:
            raise CheckFailed(
                "this GHDL (mcode backend) cannot link objects with -Wl, which NGHDL needs"
                " for ghdlserver.o",
                exc.result,
            ) from None
        raise
    return "analysed and elaborated with -Wl,stub.o, as NGHDL links ghdlserver.o"


VERILATOR_FLAGS = (
    "-O3",
    "--x-assign",
    "fast",
    "--x-initial",
    "fast",
    "--noassert",
    "-Wall",
    "--prefix",
    "Vcounter",
    "--top-module",
    "counter",
    "--cc",
    "--Mdir",
    "obj",
    "-CFLAGS",
    "-fPIC",
)  # fmt: skip  - the NgVeri flags of src/maker/ModelGeneration.py:2099-2120 that apply


def check_verilator(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    verilator = obs["verilator"].binary
    if not obs["make"].present:
        raise CheckFailed("make is not installed; NgVeri builds the verilated model with make")
    s.copy("counter.v")
    s.run([verilator, *VERILATOR_FLAGS, "counter.v"], "verilator --cc")
    s.run([obs["make"].binary, "-C", "obj", "-f", "Vcounter.mk", "Vcounter__ALL.a"],
          "make Vcounter__ALL.a")  # fmt: skip
    if not (s.workdir / "obj" / "Vcounter__ALL.a").is_file():
        raise CheckFailed("make finished but obj/Vcounter__ALL.a was not built", s.last)
    return "verilated and built the counter archive with make, as NgVeri does"


def check_icarus(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    iv = obs["iverilog"]
    vvp = iv.facts.get("vvp")
    if vvp is None:
        raise CheckFailed(f"no vvp next to {iv.binary}")
    libdir = iv.facts.get("libdir") or ""
    s.copy("tb.v")
    s.run([iv.binary, "-o", "tb.vvp", "tb.v"], "iverilog")
    res = s.run(["env", f"LD_LIBRARY_PATH={libdir}", vvp.path, "tb.vvp"], "vvp")
    if "ESIMTM_IVERILOG_OK 5" not in res.output:
        raise CheckFailed(f"vvp ran but the testbench printed: {_last_line(res)}", res)
    libs = sorted(n for n in (fs.listdir(libdir) or ()) if n.startswith("libvvp") and ".so" in n)
    if not libs:
        raise CheckFailed(
            f"no libvvp shared library in {libdir or '<iverilog prefix>/lib'}: d_cosim needs"
            " Icarus built with --enable-libvvp"
        )
    s.run(dlopen_command(f"{libdir}/{libs[0]}"), f"loading {libdir}/{libs[0]}")
    return f"testbench ran under vvp; {libs[0]} loads"


def check_kicad(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    kc = obs["kicad"]
    cli = next((c.path for c in kc.tried if c.exists and c.path.endswith("kicad-cli")), None)
    if cli is None:
        raise CheckFailed("kicad-cli not found; eSim exports netlists with it")
    s.copy("one_resistor.kicad_sch")
    s.run([cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", "net.xml",
           "one_resistor.kicad_sch"], "kicad-cli sch export netlist")  # fmt: skip
    try:
        xml = (s.workdir / "net.xml").read_text(errors="replace")
    except OSError:
        raise CheckFailed("kicad-cli exited 0 but wrote no net.xml", s.last) from None
    if '<comp ref="R1">' not in xml:
        raise CheckFailed("the exported netlist has no R1", s.last)
    return "exported a kicadxml netlist with R1"


def check_python(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    imports = obs["python-pyqt6"].facts.get("imports", {})
    failed = [m for m, r in imports.items() if not r.ok]
    if failed:
        r = imports[failed[0]]
        raise CheckFailed(f"the venv cannot import {', '.join(failed)}: {_last_line(r)}", r)
    return f"imports {', '.join(imports)}"


CHECKS: tuple[tuple[str, str, Callable], ...] = (
    ("ngspice", "ngspice-nghdl", check_ngspice),
    ("codemodels", "ngspice-nghdl", check_codemodels),
    ("ghdl", "ghdl", check_ghdl),
    ("verilator", "verilator", check_verilator),
    ("icarus", "iverilog", check_icarus),
    ("kicad", "kicad", check_kicad),
    ("python", "python-pyqt6", check_python),
)


def run_checks(
    observations: Mapping[str, Observation],
    runner: Runner | FakeRunner,
    fs: HostFS | FakeFS,
    tools: Sequence[str] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> list[CheckResult]:
    """Run every check whose tool is in ``tools`` (default: all). A tool that is not
    installed gets a result with ran=False instead of a run."""
    results = []
    for name, tool, fn in CHECKS:
        if tools is not None and tool not in tools:
            continue
        if not observations[tool].present:
            results.append(CheckResult(name, tool, False, f"{tool} is not installed", ran=False))
            continue
        start = clock()
        with tempfile.TemporaryDirectory(prefix=f"esimtm-verify-{name}-") as tmp:
            session = _Session(runner, Path(tmp))
            try:
                message = fn(session, observations, fs)
                last = session.last
                results.append(CheckResult(
                    name, tool, True, message, round(clock() - start, 2),
                    last.argv if last else (), last.rc if last else None,
                    _tail(last.output) if last else "",
                ))  # fmt: skip
            except CheckFailed as exc:
                res = exc.result or session.last
                results.append(CheckResult(
                    name, tool, False, exc.message, round(clock() - start, 2),
                    res.argv if res else (), res.rc if res else None,
                    _tail(res.output) if res else "",
                ))  # fmt: skip
    return results


def apply_checks(states: Mapping[str, ToolState], results: Sequence[CheckResult]) -> dict:
    """States with every failed check (on an installed tool) turned into BROKEN.

    The check's message becomes the reason; the state it replaces is kept in
    ``also``. A tool that is already BROKEN keeps its own reason and gets the
    check's verdict in ``also``.
    """
    out = dict(states)
    for r in results:
        if r.ok or not r.ran:
            continue
        st = out[r.tool]
        verdict = Verdict(State.BROKEN, f"check {r.name} failed: {r.message}")
        if st.state is State.BROKEN:
            out[r.tool] = replace(st, also=(*st.also, verdict))
        else:
            old = Verdict(st.state, st.reason)
            out[r.tool] = replace(st, state=State.BROKEN, reason=verdict.reason,
                                  also=(old, *st.also))  # fmt: skip
    return out


def render_checks(results: Sequence[CheckResult], width: int = 100) -> str:
    import textwrap

    lines = [f"{'CHECK':<11} {'TOOL':<14} {'RESULT':<8} {'TIME':>6}  MESSAGE"]
    for r in results:
        result = "pass" if r.ok else ("skipped" if not r.ran else "FAIL")
        head = f"{r.name:<11} {r.tool:<14} {result:<8} {r.seconds:>5.1f}s  "
        wrapped = textwrap.wrap(r.message, max(width - len(head), 30), break_long_words=False)
        lines.append(head + (wrapped[0] if wrapped else ""))
        lines += [" " * len(head) + w for w in wrapped[1:]]
    return "\n".join(lines) + "\n"


def check_json(r: CheckResult) -> dict:
    return {
        "check": r.name,
        "tool": r.tool,
        "ok": r.ok,
        "ran": r.ran,
        "message": r.message,
        "seconds": r.seconds,
        "command": list(r.command),
        "rc": r.rc,
        "tail": r.tail,
    }
