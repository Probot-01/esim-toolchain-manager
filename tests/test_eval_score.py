"""The evaluation's scoring rule (eval/score.py), on hand-made results."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "score", Path(__file__).resolve().parents[1] / "eval" / "score.py"
)
score = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(score)

NOISE = {"iverilog": "iverilog not on PATH"}


def test_a_flag_on_the_culprit_with_its_reason_is_caught():
    result = {"flagged": {"ghdl": "ghdl is the wrong variant (mcode)"}}
    assert score.outcome("F2", ["nghdl"], result) == "caught"


def test_noise_the_checker_also_raises_on_the_healthy_machine_is_not_a_detection():
    # B0 flags iverilog on every machine; on F2 that alone used to count as "vague"
    assert score.outcome("F2", ["nghdl"], {"flagged": dict(NOISE)}, {"flagged": NOISE}) == "missed"
    assert score.outcome("F2", ["nghdl"], {"flagged": dict(NOISE)}) == "vague"


def test_noise_still_counts_as_a_false_alarm_on_a_harmless_case():
    assert score.outcome("H1", [], {"flagged": dict(NOISE)}, {"flagged": NOISE}) == "false alarm"


def test_a_flag_with_a_new_reason_is_kept_even_if_the_tool_was_noisy():
    result = {"flagged": {"iverilog": "iverilog crashes: SIGBUS"}}
    assert score.outcome("F2", ["nghdl"], result, {"flagged": NOISE}) == "vague"


def test_a_crash_never_counts_as_a_detection():
    assert score.outcome("F2", ["nghdl"], {"error": "boom", "flagged": {"ghdl": "x"}}) == "missed"
