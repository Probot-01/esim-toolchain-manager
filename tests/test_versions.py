"""Specification for esimtm.versions (see dev-notes/guides/versions-spec.md and
dev-notes/guides/versions.md)."""

import json
import tomllib
from pathlib import Path

import pytest

from esimtm.versions import UNKNOWN, Version, compare, debian_compare, parse_version

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
MANIFEST = ROOT / "manifests" / "esim-2.6.toml"
DPKG_PAIRS = ROOT / "tests" / "data" / "dpkg_pairs.json"


def _tools():
    with MANIFEST.open("rb") as fh:
        return tomllib.load(fh)["tools"]


def _banner(rel):
    data = json.loads((FIXTURES / rel).read_text())
    return data["stdout"] + data["stderr"]


# ---------------------------------------------------------------- compare()
COMPARE = [
    # (a, b, expected) : plain dotted versions as tools print them
    ("45.2", "46", -1),
    ("46", "45.2", 1),
    ("5.020", "5.028", -1),
    ("5.032", "5.020", 1),
    ("9.0.6", "10.0.0", -1),
    ("1.10", "1.9", 1),
    ("9.0", "9.0.0", 0),
    ("45", "45.0", 0),
    ("4.1.0", "4.1.0", 0),
    ("9.0~rc1", "9.0", -1),
    ("9.0-rc1", "9.0", -1),
    ("9.0rc1", "9.0", -1),
    ("9.0~rc1", "9.0~rc2", -1),
    ("9.0~rc2", "9.0", -1),
    ("5.0-beta", "5.0", -1),
    ("4.1.0+dfsg", "4.1.0", 0),
    ("9.0.9~ubuntu24.04.1", "9.0.9", 0),
    ("9.0.9~ubuntu24.04.1", "9.0.10", -1),
    ("14.0", "12.0", 1),
]


@pytest.mark.parametrize(("a", "b", "expected"), COMPARE)
def test_compare(a, b, expected):
    assert compare(a, b) == expected


@pytest.mark.parametrize(("a", "b", "expected"), COMPARE)
def test_compare_is_antisymmetric(a, b, expected):
    assert compare(b, a) == -expected


# --------------------------------------------------------- debian_compare()
DEBIAN = [
    ("1:9.0.6-1", "9.0.5", 1),
    ("9.0.5", "1:9.0.6-1", -1),
    ("0:1.0", "1.0", 0),
    ("2:0.1", "1:9.9", 1),
    ("1.0", "1.0-0", 0),
    ("1.0~rc1", "1.0", -1),
    ("1.0~~", "1.0~", -1),
    ("1.0~", "1.0", -1),
    ("1.0", "1.0a", -1),
    ("1.0a", "1.0+", -1),
    ("9.0.9~ubuntu24.04.1", "9.0.9", -1),
    ("10.0.8~ubuntu24.04.1", "9.0.9~ubuntu24.04.1", 1),
    ("12.0-2build2", "12.0-3", -1),
    ("42+ds-3build1", "45.2+ds-1", -1),
    ("4.1.0+dfsg-0ubuntu2.1", "4.1.0+dfsg-0ubuntu2", 1),
    ("1.0-1", "1.0-1ubuntu1", -1),
    ("007", "7", 0),
    ("1.01", "1.1", 0),
    ("5.020-1", "5.032-1", -1),
]


@pytest.mark.parametrize(("a", "b", "expected"), DEBIAN)
def test_debian_compare(a, b, expected):
    assert debian_compare(a, b) == expected


def test_debian_compare_agrees_with_real_dpkg():
    """5,000 random pairs; expected answers from real `dpkg --compare-versions`.

    Data: eval/dpkg_differential.py (run inside esimtm/empty-24.04). Must agree 100%.
    """
    data = json.loads(DPKG_PAIRS.read_text())
    assert data["count"] == len(data["pairs"]) >= 5000
    wrong = [
        (a, b, want, got) for a, b, want in data["pairs"] if (got := debian_compare(a, b)) != want
    ]
    assert wrong == [], f"{len(wrong)} disagreements, first: {wrong[:5]}"


# ---------------------------------------------------------- parse_version()
# (fixture, tool, manifest key, version text)
BANNERS = [
    (
        "full-24.04/HOME_nghdl-simulator_install_dir_bin_ngspice_--version.json",
        "ngspice-nghdl",
        "version_regex",
        "45",
    ),
    ("empty-24.04+apt-ngspice/ngspice_--version.json", "ngspice-nghdl", "version_regex", "42"),
    ("empty-26.04+apt-ngspice/ngspice_--version.json", "ngspice-nghdl", "version_regex", "45.2"),
    ("analog-24.04/kicad-cli_version.json", "kicad", "version_regex", "9.0.9"),
    ("full-24.04/kicad-cli_version.json", "kicad", "version_regex", "9.0.9"),
    ("analog-24.04/dpkg-query_-W_kicad.json", "kicad", "fallback_version_regex", "9.0.9"),
    ("analog-24.04/verilator_--version.json", "verilator", "version_regex", "5.020"),
    ("full-24.04/verilator_--version.json", "verilator", "version_regex", "5.020"),
    ("analog-24.04/ghdl_--version.json", "ghdl", "version_regex", "4.1.0"),
    ("full-24.04+F3/ghdl_--version.json", "ghdl", "version_regex", "4.1.0"),
    (
        "full-24.04/HOME_nghdl-simulator_iverilog_bin_iverilog_-V.json",
        "iverilog",
        "version_regex",
        "14.0",
    ),
    (
        "full-24.04/env_LD_LIBRARY_PATH=HOME_nghdl-simulator_iverilog_lib"
        "_HOME_nghdl-simulator_iverilog_bin_vvp_-V.json",
        "iverilog",
        "vvp_version_regex",
        "14.0",
    ),
    ("analog-24.04/make_--version.json", "make", "version_regex", "4.3"),
    ("analog-24.04/gcc_--version.json", "gcc", "version_regex", "13.3.0"),
    (
        "full-24.04/HOME_.esim_env_bin_python3_--version.json",
        "python-pyqt6",
        "version_regex",
        "3.12.3",
    ),
]


@pytest.mark.parametrize(("rel", "tool", "key", "expected"), BANNERS)
def test_every_corpus_banner_parses(rel, tool, key, expected):
    v = parse_version(_banner(rel), _tools()[tool][key])
    assert v == Version(expected)


# Missing tools leave a fixture with rc 127 and a "not found" message.
MISSING = [
    ("empty-24.04/ngspice_--version.json", "ngspice-nghdl"),
    ("empty-24.04/kicad-cli_version.json", "kicad"),
    ("empty-26.04/verilator_--version.json", "verilator"),
    ("empty-24.04/ghdl_--version.json", "ghdl"),
    ("full-24.04/iverilog_-V.json", "iverilog"),
]


@pytest.mark.parametrize(("rel", "tool"), MISSING)
def test_not_found_output_is_unknown(rel, tool):
    assert parse_version(_banner(rel), _tools()[tool]["version_regex"]) is UNKNOWN


@pytest.mark.parametrize(
    "text", [None, "", " ", "\n\n", "garbage", "Version: ???", "��", "ngspice-", "x" * 10000]
)
def test_empty_or_garbage_is_unknown_and_never_raises(text):
    assert parse_version(text, _tools()["ngspice-nghdl"]["version_regex"]) is UNKNOWN


def test_unknown_is_a_falsy_singleton():
    # Already true today (the sentinel is part of the interface, not the logic).
    assert not UNKNOWN and repr(UNKNOWN) == "UNKNOWN"
    assert type(UNKNOWN)() is UNKNOWN


def test_bad_pattern_or_no_group_is_unknown():
    assert parse_version("ngspice-45", "(") is UNKNOWN  # does not compile
    assert parse_version("ngspice-45", r"ngspice-\d+") is UNKNOWN  # no group 1


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("9.0~alpha", "9.0~beta", -1),  # alpha < beta < rc < release (D14 docstring)
        ("9.0-beta2", "9.0~rc1", -1),
        ("9.0a1", "9.0b1", -1),
        ("14.0 (devel)", "14.0", 0),  # other trailing text is ignored
        ("garbage", "0", 0),  # no numbers at all reads as 0
    ],
)
def test_compare_decided_cases(a, b, expected):
    assert compare(a, b) == expected and compare(b, a) == -expected
