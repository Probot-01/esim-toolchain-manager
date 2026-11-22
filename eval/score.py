"""Scoring for the evaluation (ConfErr-style outcomes against the oracle).

Ground truth is the oracle (eval/oracle_truth.json): a case breaks the flows
the oracle saw fail. For each checker and case:

  case breaks a flow, the checker flags:
    the culprit tool, with the right cause      -> caught
    something, but not the culprit or not the
    right cause                                 -> vague
    nothing (or it crashed)                     -> missed
  case breaks nothing, the checker flags:
    nothing                                     -> quiet  (correct)
    anything                                    -> false alarm

The culprit of each fault is the tool its script breaks (eval/faults/<F>.sh).
"Right cause" means the culprit is flagged; for F8 the reason must also name
the lost NGHDL_HOME (the fault is a config entry, not a missing build: doctor
gap G6). A crash never counts as a detection.
"""

from __future__ import annotations

from collections import Counter

CULPRIT = {
    "F1": "ngspice-nghdl",
    "F2": "ghdl",
    "F3": "ghdl",
    "F4": "ghdl",
    "F5": "iverilog",
    "F6": "verilator",
    "F8": "ngspice-nghdl",
    "F10": "verilator",
    "F11": "ngspice-nghdl",
    "F12": "ngspice-nghdl",
    "F13": "python-pyqt6",
    "F15": "make",
}
CAUSE_WORDS = {"F8": ("NGHDL_HOME",)}
OUTCOMES = ("caught", "vague", "missed", "quiet", "false alarm")


def outcome(case: str, broken_flows: list[str], result: dict) -> str:
    flagged = {} if result.get("error") else result.get("flagged", {})
    if not broken_flows:
        return "false alarm" if flagged else "quiet"
    if not flagged:
        return "missed"
    culprit = CULPRIT[case]
    reason = flagged.get(culprit)
    if reason is None:
        return "vague"
    if not all(word in reason for word in CAUSE_WORDS.get(case, ())):
        return "vague"
    return "caught"


def summarize(per_run: list[str]) -> tuple[str, bool]:
    """(the outcome seen most often, whether the runs disagreed)."""
    counts = Counter(per_run)
    return counts.most_common(1)[0][0], len(counts) > 1
