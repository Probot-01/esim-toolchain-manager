"""The manifest parses, has no open questions, and its regexes match captured fixtures."""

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
    ("kicad", "version_regex", "full-24.04/kicad-cli_version.json", "9.0.9"),
    ("kicad", "fallback_version_regex", "analog-24.04/dpkg-query_-W_kicad.json", "9.0.9"),
    ("verilator", "version_regex", "analog-24.04/verilator_--version.json", "5.020"),
    ("ghdl", "version_regex", "analog-24.04/ghdl_--version.json", "4.1.0"),
    ("ghdl", "backend_regex", "analog-24.04/ghdl_--version.json", "llvm"),
    ("ghdl", "backend_regex", "full-24.04/ghdl_--version.json", "GCC"),
    # eval fault F3: ghdl-mcode installed. The backend is on line 3 (docs/doctor-gaps.md G1).
    ("ghdl", "backend_regex", "full-24.04+F3/ghdl_--version.json", "mcode"),
    ("make", "version_regex", "analog-24.04/make_--version.json", "4.3"),
    ("gcc", "version_regex", "analog-24.04/gcc_--version.json", "13.3.0"),
    (
        "ngspice-nghdl",
        "version_regex",
        "full-24.04/HOME_nghdl-simulator_install_dir_bin_ngspice_--version.json",
        "45",
    ),
    ("ngspice-nghdl", "version_regex", "empty-24.04+apt-ngspice/ngspice_--version.json", "42"),
    ("ngspice-nghdl", "version_regex", "empty-26.04+apt-ngspice/ngspice_--version.json", "45.2"),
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


def fixture(rel):
    return json.loads((FIXTURES / rel).read_text())


def fixture_text(rel):
    data = fixture(rel)
    return data["stdout"] + data["stderr"]


def test_manifest_parses():
    m = load_manifest()
    assert m["esim"]["version"] == "2.6"
    assert set(m["tools"]) >= {"ngspice-nghdl", "kicad", "verilator", "ghdl", "iverilog"}


def test_no_open_questions_left():
    text = MANIFEST.read_text()
    assert "TODO(verify)" not in text, "manifest still has TODO(verify) items"


def test_every_tool_says_who_set_its_limits():
    for name, tool in load_manifest()["tools"].items():
        sources = tool.get("limit_sources")
        assert sources, f"{name} has no limit_sources table"
        assert set(sources.values()) <= {"esim", "esimtm-choice"}, name


def test_detect_only_releases_have_no_package_lists():
    m = load_manifest()
    detect_only = set(m["esim"]["ubuntu_detect_only"])
    for name, tool in m["tools"].items():
        assert not detect_only & set(tool.get("packages", {})), name


@pytest.mark.parametrize(("tool", "key", "rel", "expected"), CASES)
def test_regex_matches_fixture(tool, key, rel, expected):
    assert (FIXTURES / rel).exists(), f"fixture {rel} missing"
    pattern = load_manifest()["tools"][tool][key]
    match = re.search(pattern, fixture_text(rel), re.MULTILINE)
    assert match, f"{tool}.{key} did not match {rel}"
    assert match.group(1) == expected


def test_mcode_backend_is_not_on_line_one():
    # Why eSim's doctor misses mcode: it tests only the first line (TC:286-287).
    first = fixture("full-24.04+F3/ghdl_--version.json")["stdout"].splitlines()[0]
    assert "mcode" not in first.lower()


@pytest.mark.parametrize("release", ["24.04", "26.04"])
def test_apt_ngspice_code_models_match_manifest(release):
    ng = load_manifest()["tools"]["ngspice-nghdl"]
    listing = fixture(f"empty-{release}+apt-ngspice/dpkg-L-ngspice-code-models.json")["stdout"]
    names = {line.rsplit("/", 1)[-1] for line in listing.splitlines()}
    assert ("ivlng.so" in names) == ng["apt_ships_ivlng"][release]
    assert ("ghdl.cm" in names) == ng["apt_ships_ghdl_cm"][release]
    assert all(line.startswith(ng["apt_code_model_dir"] + "/") for line in listing.splitlines())
