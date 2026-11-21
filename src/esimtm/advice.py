"""What to do about a tool that is not OK: one plain-language next step per state.

Used by ``esimtm doctor`` (text and JSON) and by the planner for the steps it
leaves to the user (SHADOWED, UNKNOWN_VERSION, anything it cannot automate)."""

from __future__ import annotations

from esimtm.classifier import State, ToolState


def next_step(state: ToolState) -> str:
    """One thing to do about a problem, in plain words. Empty for a healthy tool."""
    s, tool = state.state, state.tool
    if s.healthy:
        return ""
    if tool == "ghdl" and s is State.WRONG_VARIANT:
        return (
            "Use the llvm or gcc backend: `sudo apt install ghdl-llvm` (or ghdl-gcc), then"
            " `sudo apt purge ghdl-mcode`, and remove any ghdl in /usr/local/bin."
        )
    if tool == "ghdl" and s is State.BROKEN:
        return "Install the gcc backend, which compiles on 24.04: `sudo apt install ghdl-gcc`."
    if tool == "ngspice-nghdl":
        if "Restore NGHDL_HOME" in state.reason:
            return (
                "Add `NGHDL_HOME = <your nghdl-simulator dir>` under [NGHDL] in"
                " ~/.nghdl/config.ini. No rebuild is needed."
            )
        if s is State.SHADOWED:
            return "Point /usr/bin/ngspice back at eSim's build: `sudo apt purge ngspice`."
        return "Run eSim's simulator installer: `nghdl/install-nghdl.sh --install`."
    if tool == "iverilog" and s is not State.SHADOWED:
        return "Build Icarus with libvvp through eSim's `nghdl/install-nghdl.sh --install`."
    if tool == "python-pyqt6":
        if s is State.MISSING:
            return "Install eSim (it creates ~/.esim/env): `Ubuntu/install-eSim.sh --install`."
        return (
            "Install the missing Qt modules: `sudo apt install python3-pyqt6"
            " python3-pyqt6.qtsvg python3-pyqt6.qsci`."
        )
    if s is State.SHADOWED:
        return (
            f"Remove or rename {state.evidence.path or 'the first copy on PATH'},"
            " or put /usr/bin ahead of it on PATH."
        )
    if s is State.UNKNOWN_VERSION:
        return f"Check `{state.evidence.path} --version` by hand; esimtm cannot read it."
    if tool == "kicad":
        return "Install KiCad 9: eSim's installer adds the KiCad 9 PPA on 24.04."
    return f"Install it from Ubuntu: `sudo apt install {tool}`."
