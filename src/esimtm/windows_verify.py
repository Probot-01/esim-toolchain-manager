"""The use-emulating checks on Windows (D21).

The same inputs (``esimtm/verify/data``) and the same pass rules as on Linux.
These checks are reused as they are: ngspice's RC step response, GHDL's
``-e -Wl,stub.o`` link, and the eSim Python imports. Three are Windows versions
of their Linux twins, because the Linux ones use ``env LD_LIBRARY_PATH``,
``.so`` names and a bare ``kicad-cli``:

  codemodels  ngspice loads ghdl.cm; ivlng.dll is there (d_cosim loads it from
              PATH, windows/esim.bat:18-22)
  icarus      iverilog + vvp run the testbench with libvvp's directory on PATH
              (the loader path on Windows, CC:376)
  kicad       kicad-cli.exe exports a kicadxml netlist

The Verilator check is not applicable here. On Windows it runs from eSim's MSYS2
shell with its own make and Perl, a setup this check cannot reproduce faithfully,
so it is reported as skipped with that reason. A check for a flow the install
cannot run by design (no ivlng, no ghdl.cm) is skipped with the reason too, not failed.
"""

from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from pathlib import PureWindowsPath as WinPath

from esimtm.probes import Observation
from esimtm.verify import (
    CM_ERRORS,
    TIMEOUT,
    CheckFailed,
    CheckResult,
    _last_line,
    _Session,
    _tail,
    check_ghdl,
    check_ngspice,
    check_python,
)


class NotApplicable(Exception):
    pass


def _console(obs: Mapping[str, Observation]) -> Mapping[str, Observation]:
    """The observations with ngspice's console twin as the binary: the official build's
    ngspice.exe is the GUI one (it opens a window), ngspice_con.exe prints to stdout."""
    from dataclasses import replace

    ng = obs["ngspice-nghdl"]
    console = ng.facts.get("console")
    if not console or console == ng.binary:
        return obs
    return {**obs, "ngspice-nghdl": replace(ng, binary=console)}


def check_ngspice_win(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    return check_ngspice(s, _console(obs), fs)


def check_codemodels_win(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    ng = obs["ngspice-nghdl"]
    cm_dir = ng.facts.get("code_model_dir")
    models = [m.lower() for m in ng.facts.get("code_models", ())]
    if not ng.facts.get("custom_build"):
        # the official ngspice (eSim's fallback) is not meant to have ghdl.cm or ivlng,
        # whatever files its archive happens to carry: not applicable, not a failure
        raise NotApplicable(
            f"{ng.binary} is the official ngspice: ghdl.cm and ivlng come only with eSim's"
            " custom build, so NGHDL and d_cosim are not available on this install"
        )
    if not cm_dir:
        raise CheckFailed(f"no code-model directory next to {ng.binary}")
    if "ghdl.cm" not in models:  # only load what exists; a missing one is the failure
        raise CheckFailed(f"eSim's custom ngspice has no ghdl.cm in {cm_dir} (NGHDL needs it)")
    ghdl_cm = str(WinPath(cm_dir, "ghdl.cm"))
    (s.workdir / "cm.cir").write_text(
        f"* esimtm verify: load ghdl.cm\n.control\ncodemodel {ghdl_cm}\nquit\n.endc\n.end\n"
    )
    res = s.run([_console(obs)["ngspice-nghdl"].binary, "-b", "cm.cir"], "ngspice codemodel")
    bad = [ln.strip() for ln in res.output.splitlines() if any(e in ln for e in CM_ERRORS)]
    if bad:
        raise CheckFailed(f"ngspice could not load {ghdl_cm}: {bad[-1]}", res)
    ivlng = str(WinPath(cm_dir, "ivlng.dll"))
    if not fs.is_file(ivlng):
        raise CheckFailed(f"{ivlng} is missing (d_cosim needs it)")
    return f"ghdl.cm loads in ngspice; ivlng.dll is in {cm_dir}"


def check_icarus_win(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    iv = obs["iverilog"]
    vvp = iv.facts.get("vvp")
    if vvp is None or not vvp.exists:
        raise CheckFailed(f"no vvp.exe next to {iv.binary}")
    s.copy("tb.v")
    s.run([iv.binary, "-o", "tb.vvp", "tb.v"], "iverilog")
    libdir = iv.facts.get("libdir")
    # the runner sets these over the environment: prepend libdir to PATH, keep the rest
    env = {"PATH": f"{libdir};{os.environ.get('PATH', '')}"} if libdir else None
    res = s.runner.run([vvp.path, "tb.vvp"], timeout=TIMEOUT, cwd=str(s.workdir), env=env)
    s.last = res
    if not res.ok or "ESIMTM_IVERILOG_OK 5" not in res.output:
        raise CheckFailed(f"vvp ran but the testbench printed: {_last_line(res)}", res)
    if not iv.facts.get("libvvp"):
        return "testbench ran under vvp; this Icarus has no libvvp (d_cosim not available)"
    return f"testbench ran under vvp; libvvp is in {libdir}"


def check_kicad_win(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    kc = obs["kicad"]
    cli = kc.binary
    if not cli or not cli.lower().endswith("kicad-cli.exe"):
        raise CheckFailed("kicad-cli.exe not found; eSim exports netlists with it")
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


def check_verilator_na(s: _Session, obs: Mapping[str, Observation], fs) -> str:
    raise NotApplicable(
        "not run on Windows: NgVeri builds run in eSim's MSYS2 shell, which this check does"
        " not reproduce (docs/windows-notes.md)"
    )


CHECKS: tuple[tuple[str, str, Callable], ...] = (
    ("ngspice", "ngspice-nghdl", check_ngspice_win),
    ("codemodels", "ngspice-nghdl", check_codemodels_win),
    ("ghdl", "ghdl", check_ghdl),
    ("verilator", "verilator", check_verilator_na),
    ("icarus", "iverilog", check_icarus_win),
    ("kicad", "kicad", check_kicad_win),
    ("python", "python-pyqt6", check_python),
)


def run_checks(
    observations: Mapping[str, Observation],
    runner,
    fs,
    tools: Sequence[str] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> list[CheckResult]:
    """As verify.run_checks, with the Windows check list; a not-applicable check is
    reported with ran=False and its reason."""
    results = []
    for name, tool, fn in CHECKS:
        if tools is not None and tool not in tools:
            continue
        if tool not in observations or not observations[tool].present:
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
            except NotApplicable as exc:
                results.append(CheckResult(name, tool, False, str(exc), ran=False))
            except CheckFailed as exc:
                res = exc.result or session.last
                results.append(CheckResult(
                    name, tool, False, exc.message, round(clock() - start, 2),
                    res.argv if res else (), res.rc if res else None,
                    _tail(res.output) if res else "",
                ))  # fmt: skip
    return results
