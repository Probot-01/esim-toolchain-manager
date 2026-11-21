"""Gate 3 (docker): the real probes in each reference container match the expected table.

Each case starts a fresh container (see eval/gate3.py for how Python gets
there). `make gate3` runs the same cases and also writes eval/gate3/results.md.
"""

import importlib.util
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("gate3", REPO / "eval" / "gate3.py")
gate3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate3)

EXPECTED = gate3.load_expected()

pytestmark = [pytest.mark.docker, pytest.mark.version_stub]


def test_expected_table_names_only_manifest_tools():
    from esimtm.manifest import load_manifest

    tools = set(load_manifest().tools)
    for spec in EXPECTED.values():
        assert set(spec["tools"]) <= tools


@pytest.mark.parametrize("case", list(EXPECTED))
def test_gate3_case(case):
    if not shutil.which("docker"):
        pytest.skip("no docker")
    observed = gate3.run_case(case, EXPECTED[case])
    assert gate3.mismatches(case, EXPECTED[case], observed) == []
    if EXPECTED[case]["image"].startswith("full"):
        assert observed["esim"]["status"] == "found" and observed["doctor"]["available"]
    else:
        assert observed["esim"]["status"] == "no-esim"
