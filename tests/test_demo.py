"""The real CLI in real containers (docker): exit codes and the key lines."""

import importlib.util
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("demo", REPO / "eval" / "demo.py")
demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo)

pytestmark = pytest.mark.docker

EXPECT = {
    "empty-24.04": (1, "8 tools: 0 OK, 8 with problems"),
    "analog-24.04": (1, "ghdl BROKEN"),
    "full-24.04": (0, "8 tools: 8 OK."),
    "F3": (1, "ghdl WRONG_VARIANT"),
    "F13": (1, "python-pyqt6 BROKEN"),
}


@pytest.mark.parametrize("case", list(EXPECT))
def test_cli_in_container(case):
    if not shutil.which("docker"):
        pytest.skip("no docker")
    out = demo.run(case, demo.CASES[case])
    code, words = EXPECT[case]
    assert out["status"][0] == out["doctor"][0] == code
    assert words in out["status"][1]
    assert "eSim's own doctor" in out["doctor"][1]
