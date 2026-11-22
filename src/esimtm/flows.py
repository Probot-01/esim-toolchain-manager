"""Per-flow readiness: can the user run each eSim flow, and if not, what is in the way?

A flow is one of the things a user does in eSim (simulate a circuit, co-simulate
VHDL, ...). The manifest's ``[flows]`` table lists what each flow needs: a tool
(any problem with it blocks the flow), or one component of a tool, written
``tool:component`` (only a problem with that component blocks it). The components:

  ngspice-nghdl:binary   the ngspice eSim runs, and that it simulates
  ngspice-nghdl:ghdl.cm  the NGHDL code model, loaded by NGHDL flows only
  ngspice-nghdl:ivlng    the d_cosim adapter (ivlng.so/.vpi, ngspice >= 44)
  iverilog:binary        iverilog and vvp themselves (the Verilog Verifier)
  iverilog:libvvp        libvvp, dlopen-ed by ivlng for d_cosim only
  python-pyqt6:qt        the PyQt6 modules the GUI imports
  python-pyqt6:pip       the pip packages eSim imports (hdlparse: NgVeri)

Which component a problem is in comes from the facts the probes and the
use-emulating checks already gathered (code models present and intact, libvvp,
which venv imports failed). When a problem cannot be placed in a component, the
whole tool counts as broken, as before. Problems in eSim's config files block
the flows that read them (``esimtm.config.FLOWS_BY_CODE``).

The flow names are eSim's and the oracle's (eval/oracle.sh): simulation,
nghdl, dcosim, ngveri, kicad, gui; plus the Verilog Verifier (verifier).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from esimtm.classifier import State, ToolState

LABELS = {
    "simulation": "ngspice simulation",
    "verifier": "Verilog Verifier",
    "dcosim": "d_cosim (Icarus) co-simulation",
    "ngveri": "NgVeri (Verilator) models",
    "nghdl": "NGHDL (GHDL) VHDL co-simulation",
    "kicad": "KiCad schematic to netlist",
    "gui": "eSim GUI",
}
COMPONENTS = {
    "ngspice-nghdl": ("binary", "ghdl.cm", "ivlng"),
    "iverilog": ("binary", "libvvp"),
    "python-pyqt6": ("qt", "pip"),
}


@dataclass(frozen=True)
class Flow:
    name: str
    label: str
    ready: bool
    tools: tuple[str, ...]
    blocked_by: tuple[str, ...]  # tools with a problem this flow is affected by
    reason: str


def split(entry: str) -> tuple[str, str | None]:
    """``tool:component`` -> (tool, component); a bare ``tool`` -> (tool, None)."""
    tool, _, component = entry.partition(":")
    return tool, component or None


def flow_tools(entries: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(split(e)[0] for e in entries))


def bad_components(tool: str, state: ToolState, obs=None, checks=()) -> frozenset[str] | None:
    """The components of an unhealthy tool that are bad, or None when the problem
    cannot be placed in one (then every flow that needs the tool is blocked)."""
    if tool not in COMPONENTS or state.state is State.MISSING or obs is None:
        return None
    facts = obs.facts
    failed = [c for c in checks if c.tool == tool and not c.ok and c.ran]
    bad: set[str] = set()
    if tool == "ngspice-nghdl":
        models, damaged = facts.get("code_models", ()), facts.get("damaged", ())
        if "ghdl.cm" not in models or "ghdl.cm" in damaged:
            bad.add("ghdl.cm")  # NGHDL loads it (TC:204, eval/oracle.sh flow_nghdl)
        if not any(m.startswith("ivlng") for m in models) or any(
            m.startswith("ivlng") for m in damaged
        ):
            bad.add("ivlng")  # d_cosim only (TC:192)
        if state.state is State.OUTDATED or any(v.state is State.OUTDATED for v in state.also):
            bad.add("ivlng")  # min_version 44 is the ivlng/d_cosim requirement (CC:9)
        for c in failed:
            if c.name == "codemodels":
                msg = c.message
                named = {n for n in ("ghdl.cm", "ivlng") if n in msg}
                bad |= named or {"ghdl.cm", "ivlng"}
            else:  # the simulation check: the binary itself does not simulate
                bad.add("binary")
        exercised = {c.name for c in checks if c.tool == tool and c.ran and c.ok}
        if not bad and {"ngspice", "codemodels"} <= exercised:
            # every component was used, as eSim uses it, and works: the problem is where
            # the build is (e.g. a stale NGHDL_HOME), which the config findings cover
            return frozenset()
    elif tool == "iverilog":
        if not facts.get("libvvp"):
            bad.add("libvvp")  # dlopen-ed by ngspice's ivlng (CC:316-338)
        for c in failed:
            bad.add("libvvp" if "libvvp" in c.message else "binary")
    elif tool == "python-pyqt6":
        for module, res in facts.get("imports", {}).items():
            if not res.ok:
                bad.add("qt" if module.startswith("PyQt6") else "pip")
        if failed and not bad:  # the python check reuses these imports (verify.check_python)
            bad.add("qt")
    return frozenset(bad) or None


def readiness(
    flows: Mapping[str, tuple[str, ...]],
    states: Mapping[str, ToolState],
    config: Mapping[str, list[str]] | None = None,
    observations: Mapping | None = None,
    checks=(),
    unavailable: Mapping[str, str] | None = None,
) -> list[Flow]:
    """``config``: flow -> short descriptions of config-file problems that block it
    (eSim's NGHDL and NgVeri read ~/.nghdl/config.ini directly; esimtm.config)."""
    observations = observations or {}
    bad = {
        t: bad_components(t, s, observations.get(t), checks)
        for t, s in states.items()
        if not s.state.healthy
    }
    out = []
    for name, entries in flows.items():
        blocked: list[str] = []
        parts: list[str] = []
        for entry in entries:
            tool, component = split(entry)
            if tool not in bad or tool in blocked:
                continue
            broken = bad[tool]
            if component is None or broken is None or component in broken:
                blocked.append(tool)
                where = f" ({', '.join(sorted(broken))})" if broken else ""
                parts.append(f"{tool} is {states[tool].state.name}{where}")
        cfg = list((config or {}).get(name, ()))
        parts += [f"config: {c}" for c in cfg]
        why_not = (unavailable or {}).get(name)
        if why_not:  # by the install's design, not a fault (Windows: esimtm.windows)
            parts.append(f"not available on this install: {why_not}")
        reason = "; ".join(parts) if parts else "all its tools are OK"
        ready = not blocked and not cfg and not why_not
        out.append(Flow(name, LABELS.get(name, name), ready, flow_tools(entries),
                        tuple(blocked), reason))  # fmt: skip
    return out


def render(flows: list[Flow]) -> list[str]:
    if not flows:
        return []
    width = max(len(f.label) for f in flows)
    lines = ["Flows (can you run it in eSim?):"]
    for f in flows:
        mark = "ready" if f.ready else "NOT READY"
        lines.append(f"  {f.label:<{width}}  {mark}" + ("" if f.ready else f": {f.reason}"))
    return lines


def to_json(flows: list[Flow]) -> list[dict]:
    return [
        {
            "flow": f.name,
            "label": f.label,
            "ready": f.ready,
            "tools": list(f.tools),
            "blocked_by": list(f.blocked_by),
            "reason": f.reason,
        }
        for f in flows
    ]
