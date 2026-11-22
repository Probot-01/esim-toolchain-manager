"""One state per tool, from the manifest, the probes and (if available) eSim's doctor.

States, most serious first. When several apply, the first one wins and the
others are kept in ``also``:

  BROKEN           present, but does not work (will not run, cannot compile,
                   a damaged code model, a venv that cannot import PyQt6)
  WRONG_VARIANT    present, but the wrong kind: mcode GHDL, an apt ngspice
                   instead of eSim's NGHDL build, an iverilog without libvvp
  SHADOWED         the right tool is installed, but another copy earlier on
                   PATH (or in place of eSim's /usr/bin/ngspice symlink) is
                   the one that runs
  MISSING          not found anywhere eSim looks
  UNKNOWN_VERSION  present and runs, but its version cannot be read
  OUTDATED         below the manifest's min_version
  TOO_NEW          past tested_max (or at too_new_from): a warning, not a failure
  OK

Each result carries a reason a person can act on and the evidence behind
it (path, real path, version, owning package).

Version parsing and comparison belong to ``esimtm.versions``.
The classifier reaches them only through ``parse_version`` and
``compare_versions`` below, so there is one place where that module is used.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from esimtm import versions
from esimtm.manifest import NO_VERSION, Manifest, Tool
from esimtm.probes import Candidate, Observation


class State(enum.Enum):
    BROKEN = "broken"
    WRONG_VARIANT = "wrong-variant"
    SHADOWED = "shadowed"
    MISSING = "missing"
    UNKNOWN_VERSION = "unknown-version"
    OUTDATED = "outdated"
    TOO_NEW = "too-new"
    OK = "ok"

    @property
    def healthy(self) -> bool:
        """Good enough for eSim's flows (TOO_NEW is a warning only)."""
        return self in (State.OK, State.TOO_NEW)


PRECEDENCE = tuple(State)  # declaration order above is the precedence order


# --------------------------------------------------------------------- the seam
def parse_version(text: str | None, regex: str):
    """The version in ``text``, or versions.UNKNOWN. Delegates to esimtm.versions."""
    return versions.parse_version(text, regex)


def compare_versions(a: str, b: str) -> int:
    """-1, 0 or 1. Delegates to esimtm.versions.compare."""
    return versions.compare(a, b)


# ------------------------------------------------------------------- results
@dataclass(frozen=True)
class Evidence:
    path: str | None = None
    realpath: str | None = None
    version: str | None = None
    package: str | None = None
    source: str | None = None
    extra: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Verdict:
    state: State
    reason: str


@dataclass(frozen=True)
class ToolState:
    tool: str
    state: State
    reason: str
    evidence: Evidence
    also: tuple[Verdict, ...] = ()
    doctor_ok: bool | None = None  # eSim's doctor verdict for this tool, None if not run
    doctor_detail: tuple[str, ...] = field(default_factory=tuple)

    @property
    def differs_from_doctor(self) -> bool:
        return self.doctor_ok is not None and self.doctor_ok != self.state.healthy


# Which ToolchainCheck keys (TC:152-339) speak about which manifest tool.
DOCTOR_KEYS = {
    "ngspice": "ngspice-nghdl",
    "codemodel_dir": "ngspice-nghdl",
    "ivlng": "ngspice-nghdl",
    "ghdl_cm": "ngspice-nghdl",
    "nghdl_config": "ngspice-nghdl",
    "nghdl_release": "ngspice-nghdl",
    "iverilog": "iverilog",
    "vvp": "iverilog",
    "libvvp": "iverilog",
    "verilator": "verilator",
    "make": "make",
    "gcc": "gcc",
    "ghdl": "ghdl",
}


def _first_line(text: str | None) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


def _min_for(tool: Tool, release: str | None) -> str | None:
    minimum = tool.min_version
    if isinstance(minimum, Mapping):
        minimum = minimum.get(release) if release else None
    if not isinstance(minimum, str) or minimum == NO_VERSION:
        return None
    return minimum


_LEADING = re.compile(r"\d+(?:\.\d+)*")


def _above_tested(version: str, tested: str) -> bool:
    """version > tested_max, where "45.x" means "anything in the 45 series"."""
    if tested.endswith(".x"):
        base = tested[:-2]
        m = _LEADING.match(version)
        width = base.count(".") + 1
        head = ".".join(m.group(0).split(".")[:width]) if m else version
        return compare_versions(head, base) > 0
    return compare_versions(version, tested) > 0


def beyond_tested(tool: Tool, version: str) -> bool:
    """Is ``version`` past what esimtm has tested for ``tool``? At or above too_new_from
    when the manifest sets it, else above tested_max. False when neither is set.
    The TOO_NEW state and ``esimtm update``'s ceiling both use this."""
    if tool.too_new_from:
        return compare_versions(version, tool.too_new_from) >= 0
    return bool(tool.tested_max) and _above_tested(version, tool.tested_max)


def _version_verdicts(tool: Tool, version: str, release: str | None) -> list[Verdict]:
    out = []
    minimum = _min_for(tool, release)
    if minimum and compare_versions(version, minimum) < 0:
        out.append(Verdict(State.OUTDATED, f"{tool.name} {version} is below the minimum {minimum}"))
    if tool.too_new_from:
        if beyond_tested(tool, version):
            out.append(
                Verdict(
                    State.TOO_NEW,
                    f"{tool.name} {version} is newer than tested ({tool.tested_max});"
                    " it may work, but esimtm has not verified it",
                )
            )
    elif beyond_tested(tool, version):
        out.append(
            Verdict(
                State.TOO_NEW,
                f"{tool.name} {version} is newer than the newest tested ({tool.tested_max})",
            )
        )
    return out


def _runs(result) -> bool:
    return result is not None and result.rc not in (124, 126, 127) and not result.timed_out


def _not_running(obs: Observation, result, what: str) -> Verdict:
    detail = _first_line(result.stderr) or _first_line(result.stdout) or f"rc {result.rc}"
    return Verdict(State.BROKEN, f"{what} at {obs.binary} does not run: {detail}")


def _shadow_verdict(obs: Observation) -> Verdict | None:
    """A PATH-resolved binary that is unowned while a later PATH hit belongs to a package."""
    if obs.source != "path" or not obs.path_hits:
        return None
    first = obs.path_hits[0]
    for later in obs.path_hits[1:]:
        if later.realpath != first.realpath and later.package and not first.package:
            return Verdict(
                State.SHADOWED,
                f"{first.path} (not from any package) comes first on PATH and hides"
                f" {later.path} (package {later.package})",
            )
    return None


# --------------------------------------------------------------- per tool
def _ngspice(tool: Tool, obs: Observation, version: str | None) -> list[Verdict]:
    f = obs.facts
    out = []
    prov = f.get("provenance")
    build = f.get("nghdl_build")
    if prov != "nghdl":
        what = "apt's ngspice" if prov == "apt" else "an ngspice that is not eSim's build"
        reason = (
            f"eSim would run {what} ({obs.binary}"
            + (f", version {version}" if version else "")
            + "), not eSim's NGHDL build: no ghdl.cm"
            + ("" if "ivlng.so" in f.get("apt_code_models", ()) else " and no ivlng")
        )
        if build and not f.get("nghdl_home"):
            # doctor gap G6: the build is fine, the config lost NGHDL_HOME
            reason += (
                f". eSim's build is still at {build}, but ~/.nghdl/config.ini has no"
                " [NGHDL] NGHDL_HOME, so eSim fell back to PATH. Restore NGHDL_HOME;"
                " no rebuild needed"
            )
        elif not build:
            reason += ". eSim's NGHDL build is not installed"
        out.append(Verdict(State.WRONG_VARIANT, reason))
        return out
    models = set(f.get("code_models", ()))
    missing = [m for m in ("ghdl.cm",) if m not in models]
    if not any(m.startswith("ivlng") for m in models):
        missing.append("ivlng.so/ivlng.vpi")
    if f.get("code_model_dir") is None:
        out.append(Verdict(State.BROKEN, f"no code-model directory next to {obs.realpath}"))
    elif missing:
        out.append(
            Verdict(
                State.BROKEN,
                f"eSim's ngspice build lacks {', '.join(missing)} in {f['code_model_dir']}",
            )
        )
    if f.get("damaged"):
        out.append(
            Verdict(
                State.BROKEN,
                f"damaged code model(s) in {f['code_model_dir']}: {', '.join(f['damaged'])}"
                " (truncated: the ELF section table is past the end of the file)",
            )
        )
    first = obs.path_hits[0] if obs.path_hits else None
    if first and first.realpath != obs.realpath:
        out.append(
            Verdict(
                State.SHADOWED,
                f"`ngspice` on PATH is {first.path} -> {first.realpath}"
                + (f" (package {first.package})" if first.package else "")
                + f", not eSim's build {obs.realpath}. eSim itself still uses its build",
            )
        )
    return out


def _ghdl(tool: Tool, obs: Observation) -> list[Verdict]:
    out = []
    backend = obs.facts.get("backend")
    allowed = tuple(tool.get("allowed_backends", ()))
    if backend and backend not in allowed:
        out.append(
            Verdict(
                State.WRONG_VARIANT,
                f"{obs.binary} uses the {backend} backend; NGHDL needs {' or '.join(allowed)}"
                " (`ghdl -e -Wl,...` fails with mcode)",
            )
        )
    smoke = obs.facts.get("smoke")
    if smoke is not None and not smoke.ok:
        out.append(
            Verdict(
                State.BROKEN,
                f"{obs.binary} cannot compile a one-line VHDL entity: "
                + (_first_line(smoke.stderr) or f"rc {smoke.rc}"),
            )
        )
    return out


def _iverilog(tool: Tool, obs: Observation) -> list[Verdict]:
    out = []
    f = obs.facts
    vvp: Candidate | None = f.get("vvp")
    if vvp is None:
        out.append(Verdict(State.BROKEN, f"iverilog at {obs.binary} has no vvp runtime"))
    elif not _runs(f.get("vvp_version")):
        res = f["vvp_version"]
        detail = _first_line(res.stderr) or f"rc {res.rc}"
        out.append(Verdict(State.BROKEN, f"vvp at {vvp.path} does not run: {detail}"))
    if not f.get("libvvp"):
        where = f.get("libdir") or "<iverilog prefix>/lib"
        out.append(
            Verdict(
                State.WRONG_VARIANT,
                f"iverilog at {obs.binary} has no libvvp in {where}: it was built without"
                " --enable-libvvp (apt's is), so d_cosim cannot run",
            )
        )
    return out


def _python(tool: Tool, obs: Observation) -> list[Verdict]:
    failed = [(module, res) for module, res in obs.facts.get("imports", {}).items() if not res.ok]
    if not failed:
        return []
    names = ", ".join(m for m, _ in failed)
    detail = next(
        (line for _, r in failed for line in reversed(r.stderr.splitlines()) if line.strip()),
        "",
    )
    return [Verdict(State.BROKEN, f"eSim's venv ({obs.binary}) cannot import {names}: {detail}")]


def classify_tool(
    tool: Tool, obs: Observation, release: str | None = None
) -> tuple[list[Verdict], Evidence]:
    verdicts: list[Verdict] = []
    version_text = None
    if not obs.present:
        places = (c.path if c.source != "path" else f"PATH ({c.path})" for c in obs.tried)
        tried = ", ".join(dict.fromkeys(places)) or "PATH"
        verdicts.append(Verdict(State.MISSING, f"{tool.name} not found (looked at: {tried})"))
        return verdicts, Evidence()

    result = obs.version
    regex = tool.version_regex
    if tool.name == "kicad" and obs.facts.get("version_source") == "dpkg":
        result = obs.facts["fallback"]
        regex = tool.get("fallback_version_regex")
    if result is not None and not _runs(result) and tool.name != "kicad":
        verdicts.append(_not_running(obs, result, tool.name))
    elif result is not None:
        parsed = parse_version(result.output, regex)
        version_text = str(parsed) if parsed else None

    specific = {
        "ngspice-nghdl": lambda: _ngspice(tool, obs, version_text),
        "ghdl": lambda: _ghdl(tool, obs),
        "iverilog": lambda: _iverilog(tool, obs),
        "python-pyqt6": lambda: _python(tool, obs),
    }.get(tool.name)
    if specific:
        verdicts += specific()
    shadow = _shadow_verdict(obs)
    if shadow:
        verdicts.append(shadow)

    if tool.check == "version" and not any(v.state is State.BROKEN for v in verdicts):
        if version_text is None:
            verdicts.append(
                Verdict(
                    State.UNKNOWN_VERSION,
                    f"{obs.binary} runs, but no version matching {regex!r} is in its output: "
                    + repr(_first_line(result.output if result else "")),
                )
            )
        else:
            verdicts += _version_verdicts(tool, version_text, release)

    extra = []
    if tool.name == "ghdl" and obs.facts.get("backend"):
        extra.append(("backend", obs.facts["backend"]))
    if tool.name == "ngspice-nghdl" and obs.facts.get("provenance"):
        extra.append(("provenance", obs.facts["provenance"]))
    if tool.name == "iverilog":
        extra.append(("libvvp", "yes" if obs.facts.get("libvvp") else "no"))
    evidence = Evidence(
        path=obs.binary,
        realpath=obs.realpath,
        version=version_text,
        package=obs.package,
        source=obs.source,
        extra=tuple(extra),
    )
    return verdicts, evidence


def classify(
    manifest: Manifest,
    observations: Mapping[str, Observation],
    findings: Iterable | None = None,
    release: str | None = None,
) -> dict[str, ToolState]:
    """One ToolState per manifest tool, in install order.

    ``findings`` are doctor findings (esimtm.doctor_adapter.Finding), used only
    to record what eSim's doctor said next to our verdict: they never change
    our state (the doctor's gaps G1-G7 are why esimtm exists).
    """
    by_tool: dict[str, list] = {}
    for finding in findings or ():
        tool = DOCTOR_KEYS.get(finding.key)
        if tool:
            by_tool.setdefault(tool, []).append(finding)
    states = {}
    for name in manifest.install_order:
        tool = manifest.tools[name]
        verdicts, evidence = classify_tool(tool, observations[name], release)
        if not verdicts:
            verdicts = [Verdict(State.OK, _ok_reason(tool, evidence))]
        verdicts.sort(key=lambda v: PRECEDENCE.index(v.state))
        top, rest = verdicts[0], tuple(verdicts[1:])
        doc = by_tool.get(name)
        states[name] = ToolState(
            tool=name,
            state=top.state,
            reason=top.reason,
            evidence=evidence,
            also=rest,
            doctor_ok=all(f.ok for f in doc) if doc else None,
            doctor_detail=tuple(
                f"[{'OK' if f.ok else 'MISSING'}] {f.label}: {f.detail or f.path}"
                for f in doc or ()
            ),
        )
    return states


def _ok_reason(tool: Tool, ev: Evidence) -> str:
    bits = [ev.path or tool.name]
    if ev.version:
        bits.append(ev.version)
    if ev.package:
        bits.append(f"package {ev.package}")
    return "found: " + ", ".join(bits)
