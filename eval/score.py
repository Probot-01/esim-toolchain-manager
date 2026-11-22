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

Noise is not a detection: a flag the checker also raises, with the same reason,
on the healthy machine (H0, same run) is ignored when judging a fault. It still
counts as a false alarm on the cases that break nothing. (Only B0 has such
flags: "iverilog not on PATH", which is normal on a working eSim install.)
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

# Held-out faults (eval/faults/heldout), fixed before they were first run: the tool(s)
# whose report counts as naming the right culprit, and words the reason must contain.
HELDOUT_CULPRIT = {
    "HO1": ("ngspice-nghdl", "iverilog"),  # config names a tree that moved
    "HO2": ("ngspice-nghdl",),  # ngspice not on PATH
    "HO3": ("ghdl", "verilator", "gcc"),  # the compilers cannot write temp files
    "HO4": ("gcc",),
    "HO5": ("python-pyqt6",),  # the eSim venv lacks hdlparse
    "HO6": ("ghdl",),
}
HELDOUT_CAUSE_WORDS = {"HO3": ("ermission denied",)}
OUTCOMES = ("caught", "vague", "missed", "quiet", "false alarm")


def outcome(case: str, broken_flows: list[str], result: dict, healthy: dict | None = None) -> str:
    """``healthy`` is the same checker's result on H0 in the same run (its noise)."""
    flagged = {} if result.get("error") else result.get("flagged", {})
    if not broken_flows:
        return "false alarm" if flagged else "quiet"
    noise = (healthy or {}).get("flagged", {}) if healthy and not healthy.get("error") else {}
    flagged = {t: r for t, r in flagged.items() if noise.get(t) != r}
    if not flagged:
        return "missed"
    culprits = CULPRIT.get(case) or HELDOUT_CULPRIT[case]
    culprits = (culprits,) if isinstance(culprits, str) else culprits
    words = CAUSE_WORDS.get(case) or HELDOUT_CAUSE_WORDS.get(case, ())
    for culprit in culprits:
        reason = flagged.get(culprit)
        if reason is not None and all(word in reason for word in words):
            return "caught"
    return "vague"


def summarize(per_run: list[str]) -> tuple[str, bool]:
    """(the outcome seen most often, whether the runs disagreed)."""
    counts = Counter(per_run)
    return counts.most_common(1)[0][0], len(counts) > 1
