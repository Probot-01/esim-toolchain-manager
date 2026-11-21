"""The draft manifest parses, and its version regexes match the captured fixtures."""

import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "manifests" / "esim-2.6.toml"
FIXTURES = ROOT / "fixtures"

# (tool, regex key, fixture path, expected group 1)
CASES = [
    ("kicad", "version_regex", "analog-24.04/kicad-cli_version.json", "9.0.9"),
    ("verilator", "version_regex", "analog-24.04/verilator_--version.json", "5.020"),
    ("ghdl", "version_regex", "analog-24.04/ghdl_--version.json", "4.1.0"),
    ("ghdl", "backend_regex", "analog-24.04/ghdl_--version.json", "llvm"),
    ("make", "version_regex", "analog-24.04/make_--version.json", "4.3"),
    ("gcc", "version_regex", "analog-24.04/gcc_--version.json", "13.3.0"),
    ("kicad", "version_regex", "full-24.04/kicad-cli_version.json", "9.0.9"),
    ("ghdl", "backend_regex", "full-24.04/ghdl_--version.json", "GCC"),
    (
        "ngspice-nghdl",
        "version_regex",
        "full-24.04/HOME_nghdl-simulator_install_dir_bin_ngspice_--version.json",
        "45",
    ),
    (
        "iverilog",
        "version_regex",
        "full-24.04/HOME_nghdl-simulator_iverilog_bin_iverilog_-V.json",
        "14.0",
    ),
    (
        "iverilog",
        "vvp_version_regex",
        "full-24.04/env_LD_LIBRARY_PATH=HOME_nghdl-simulator_iverilog_lib"
        "_HOME_nghdl-simulator_iverilog_bin_vvp_-V.json",
        "14.0",
    ),
    (
        "python-pyqt6",
        "version_regex",
        "full-24.04/HOME_.esim_env_bin_python3_--version.json",
        "3.12.3",
    ),
]


def load_manifest():
    with MANIFEST.open("rb") as fh:
        return tomllib.load(fh)


def fixture_text(rel):
    data = json.loads((FIXTURES / rel).read_text())
    return data["stdout"] + data["stderr"]


def test_manifest_parses():
    m = load_manifest()
    assert m["esim"]["version"] == "2.6"
    assert set(m["tools"]) >= {"ngspice-nghdl", "kicad", "verilator", "ghdl", "iverilog"}


@pytest.mark.parametrize(("tool", "key", "rel", "expected"), CASES)
def test_regex_matches_fixture(tool, key, rel, expected):
    path = FIXTURES / rel
    if not path.exists():
        pytest.skip(f"fixture {rel} not captured")
    pattern = load_manifest()["tools"][tool][key]
    match = re.search(pattern, fixture_text(rel), re.MULTILINE)
    assert match, f"{tool}.{key} did not match {rel}"
    assert match.group(1) == expected


# `ghdl --version` from ghdl-mcode 4.1.0, as seen in eval fault cases F2/F3. The
# backend is on line 3, which eSim's doctor never reads (docs/doctor-gaps.md G1).
GHDL_MCODE = (
    "GHDL 4.1.0 (Ubuntu 4.1.0+dfsg-0ubuntu2.1) [Dunoon edition]\n"
    " Compiled with GNAT Version: 13.3.0\n"
    " static elaboration, mcode JIT code generator\n"
)


def test_backend_regex_detects_mcode():
    pattern = load_manifest()["tools"]["ghdl"]["backend_regex"]
    assert re.search(pattern, GHDL_MCODE, re.MULTILINE).group(1) == "mcode"
    assert "mcode" not in GHDL_MCODE.splitlines()[0].lower()  # why the doctor misses it
