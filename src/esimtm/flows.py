"""Per-flow readiness: can the user run each eSim flow, and if not, which tool is in the way?

A flow is one of the things a user does in eSim (simulate a circuit, co-simulate
VHDL, ...). The manifest's ``[flows]`` table says which tools each flow needs,
from the flow tags of eSim's own doctor (src/maker/ToolchainCheck.py:41-49 and
each Check's ``flows``). A flow is ready when every tool it needs is healthy
(OK or TOO_NEW); otherwise it is blocked by the tools that are not, and the
reason is theirs.

The flow names are eSim's and the oracle's (eval/oracle.sh): simulation,
nghdl, dcosim, ngveri, kicad, gui; plus the Verilog Verifier (verifier).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from esimtm.classifier import ToolState

LABELS = {
    "simulation": "ngspice simulation",
    "verifier": "Verilog Verifier",
    "dcosim": "d_cosim (Icarus) co-simulation",
    "ngveri": "NgVeri (Verilator) models",
    "nghdl": "NGHDL (GHDL) VHDL co-simulation",
    "kicad": "KiCad schematic to netlist",
    "gui": "eSim GUI",
}


@dataclass(frozen=True)
class Flow:
    name: str
    label: str
    ready: bool
    tools: tuple[str, ...]
    blocked_by: tuple[str, ...]  # tools that are not healthy
    reason: str


def readiness(
    flows: Mapping[str, tuple[str, ...]],
    states: Mapping[str, ToolState],
    config: Mapping[str, list[str]] | None = None,
) -> list[Flow]:
    """``config``: flow -> short descriptions of config-file problems that block it
    (eSim's NGHDL and NgVeri read ~/.nghdl/config.ini directly; esimtm.config)."""
    out = []
    for name, tools in flows.items():
        bad = tuple(t for t in tools if not states[t].state.healthy)
        cfg = list((config or {}).get(name, ()))
        parts = [f"{t} is {states[t].state.name}" for t in bad] + [f"config: {c}" for c in cfg]
        reason = "; ".join(parts) if parts else "all its tools are OK"
        ready = not bad and not cfg
        out.append(Flow(name, LABELS.get(name, name), ready, tuple(tools), bad, reason))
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
