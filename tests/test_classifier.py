"""classifier: a truth table with one machine per state, and doctor gaps G1-G7.

Every test here that needs versions read or compared is marked
``version_stub``: until esimtm.versions is written (Saad, D4) the classifier's
seam points at tests/version_stub.py; once it works, the same tests use it.

The doctor's verdicts come from the real ``esim --doctor`` reports saved in
eval/doctor/<case>.txt (Phase 1), read with doctor_adapter.parse_report.
"""

from pathlib import Path

import pytest
from corpus import ENV, FIXTURES, HOME, world
from test_hostfs import elf64

from esimtm import classifier
from esimtm.classifier import State, classify
from esimtm.doctor_adapter import Finding, parse_report
from esimtm.esim_locator import locate
from esimtm.manifest import load_manifest
from esimtm.probes import probe_all
from esimtm.runner import Result, load_fixture

pytestmark = pytest.mark.version_stub

M = load_manifest()
DOCTOR = Path(__file__).resolve().parent.parent / "eval" / "doctor"
NGHDL = f"{HOME}/nghdl-simulator"
APT_24 = FIXTURES / "empty-24.04+apt-ngspice"
F3 = FIXTURES / "full-24.04+F3"


def doctor(case: str) -> tuple[Finding, ...]:
    return parse_report((DOCTOR / f"{case}.txt").read_text())


def states(fs, run, release="24.04", findings=None, env=ENV):
    loc = locate(fs, run, env, M.esim.version)
    return classify(M, probe_all(M, fs, run, env, loc), findings, release)


def full():
    return world("full-24.04")


def unowned(run, path):
    run.add(Result(("dpkg", "-S", path), 1, "", f"dpkg-query: no path found matching {path}\n"))


def put_tool(fs, run, path, version_args, output, stderr=""):
    fs.add(path)
    unowned(run, path)
    run.add(Result((path, *version_args), 0, output, stderr))


# ----------------------------------------------------------------- truth table
def case_ok():
    return full(), "verilator"


def case_missing():
    return world("empty-24.04"), "verilator"


def case_broken():  # analog-24.04: ghdl-llvm answers --version but cannot compile (G3)
    return world("analog-24.04"), "ghdl"


def case_wrong_variant():  # full-24.04+F3: the wrapper picks mcode (G1)
    return world("full-24.04", "full-24.04+F3"), "ghdl"


def case_shadowed():  # an unowned Verilator 5.020 copy ahead of the apt one
    (fs, run) = full()
    put_tool(fs, run, "/usr/local/bin/verilator", ["--version"], "Verilator 5.020 2024-01-01\n")
    return (fs, run), "verilator"


def case_unknown_version():
    (fs, run) = full()
    run.add(Result(("/usr/bin/verilator", "--version"), 0, "verilator (custom build)\n", ""))
    return (fs, run), "verilator"


def case_outdated():  # Verilator 4 as the only Verilator (G4)
    (fs, run) = full()
    run.add(Result(("/usr/bin/verilator", "--version"), 0, "Verilator 4.038 2020-07-11\n", ""))
    return (fs, run), "verilator"


def case_too_new():  # KiCad 10 (eval F7: still passes every flow, so a warning)
    (fs, run) = full()
    run.add(Result(("/usr/bin/kicad-cli", "version"), 0, "10.0.8\n", ""))
    return (fs, run), "kicad"


TRUTH = {
    State.OK: case_ok,
    State.MISSING: case_missing,
    State.BROKEN: case_broken,
    State.WRONG_VARIANT: case_wrong_variant,
    State.SHADOWED: case_shadowed,
    State.UNKNOWN_VERSION: case_unknown_version,
    State.OUTDATED: case_outdated,
    State.TOO_NEW: case_too_new,
}


def test_truth_table_covers_every_state():
    assert set(TRUTH) == set(State)


@pytest.mark.parametrize("expected", list(TRUTH), ids=lambda s: s.name)
def test_truth_table(expected):
    (fs, run), tool = TRUTH[expected]()
    got = states(fs, run)[tool]
    assert got.state is expected, got.reason
    assert got.reason


def test_full_24_04_is_all_ok_and_agrees_with_the_doctor():
    got = states(*full(), findings=doctor("H0"))
    assert {t: s.state for t, s in got.items()} == dict.fromkeys(M.tools, State.OK)
    assert not any(s.differs_from_doctor for s in got.values())
    ng = got["ngspice-nghdl"]
    assert ng.evidence.version == "45" and ("provenance", "nghdl") in ng.evidence.extra
    assert got["gcc"].evidence.package == "gcc-13-x86-64-linux-gnu"
    assert got["python-pyqt6"].doctor_ok is None  # the doctor has no PyQt check


def test_precedence_keeps_the_rest_in_also():
    (fs, run), _ = case_shadowed()
    run.add(Result(("/usr/local/bin/verilator", "--version"), 0, "Verilator 4.038 2020\n", ""))
    got = states(fs, run)["verilator"]
    assert got.state is State.SHADOWED
    assert [v.state for v in got.also] == [State.OUTDATED]
    assert list(classifier.PRECEDENCE)[:3] == [State.BROKEN, State.WRONG_VARIANT, State.SHADOWED]


# ------------------------------------------------------------- doctor gaps
def test_g1_mcode_is_wrong_variant_where_the_doctor_says_ok():
    got = states(*world("full-24.04", "full-24.04+F3"), findings=doctor("F3"))["ghdl"]
    assert got.state is State.WRONG_VARIANT and "mcode" in got.reason
    assert got.doctor_ok is True and got.differs_from_doctor


def test_g2_shadowing_mcode_in_usr_local():
    """Composed eval F2: F3's real mcode banner and smoke, at an unowned /usr/local/bin/ghdl."""
    fs, run = full()
    banner = load_fixture(F3 / "usr_bin_ghdl_--version.json")
    put_tool(fs, run, "/usr/local/bin/ghdl", ["--version"], banner.stdout)
    for step in ("-a_t.vhdl", "-e_t"):
        smoke = load_fixture(F3 / f"usr_bin_ghdl_{step}.json")
        run.add(Result(("/usr/local/bin/ghdl", *smoke.argv[1:]), smoke.rc, smoke.stdout, ""))
    got = states(fs, run, findings=doctor("F2"))["ghdl"]
    assert got.state is State.WRONG_VARIANT and got.evidence.path == "/usr/local/bin/ghdl"
    assert [v.state for v in got.also] == [State.SHADOWED]
    assert "/usr/bin/ghdl (package ghdl-common)" in got.also[0].reason
    assert got.differs_from_doctor


def test_g3_ghdl_that_cannot_compile_is_broken():
    got = states(*world("analog-24.04"), findings=doctor("F4"))["ghdl"]
    assert got.state is State.BROKEN and "libLLVM-18.so.18.1" in got.reason
    assert got.differs_from_doctor  # F4's doctor: GHDL [OK]


def test_g4_versions_are_compared():
    (fs, run), _ = case_outdated()
    got = states(fs, run, findings=doctor("F6"))["verilator"]
    assert got.state is State.OUTDATED and "below the minimum 5" in got.reason
    assert got.differs_from_doctor  # "found: Verilator 4.038" under [OK]


def f8_machine():
    """Composed eval F8: NGHDL_HOME dropped from ~/.nghdl/config.ini, apt ngspice 42 at
    /usr/bin/ngspice (real dpkg -S and --version answers from empty-24.04+apt-ngspice)."""
    fs, run = full()
    cfg = f"{HOME}/.nghdl/config.ini"
    fs.add(cfg, "\n".join(ln for ln in fs.read_text(cfg).splitlines() if "NGHDL_HOME =" not in ln))
    del fs.links["/usr/bin/ngspice"]
    fs.add("/usr/bin/ngspice")
    for name in ("dpkg_-S_usr_bin_ngspice.json", "usr_bin_ngspice_--version.json"):
        run.add(load_fixture(APT_24 / name))
    return fs, run


def test_g4_g6_apt_ngspice_after_nghdl_home_is_lost():
    got = states(*f8_machine(), findings=doctor("F8"))["ngspice-nghdl"]
    assert got.state is State.WRONG_VARIANT and got.evidence.package == "ngspice"
    assert [v.state for v in got.also] == [State.OUTDATED]  # 42 < 44 (G4)
    # G6: the doctor says "Reinstall the eSim simulator build"; the build is fine.
    assert "Restore NGHDL_HOME; no rebuild needed" in got.reason
    assert f"still at {NGHDL}" in got.reason
    hints = [f.hint for f in doctor("F8") if f.key == "codemodel_dir"]
    assert "Reinstall the eSim simulator build" in hints[0]


def test_g5_truncated_ivlng_is_broken():
    fs, run = full()
    whole = elf64(shoff=4360)
    fs.add(f"{NGHDL}/install_dir/lib/ngspice/ivlng.so", whole[: len(whole) // 2])
    got = states(fs, run, findings=doctor("F11"))["ngspice-nghdl"]
    assert got.state is State.BROKEN and "ivlng.so" in got.reason and "truncated" in got.reason
    assert got.doctor_ok is True and got.differs_from_doctor


def test_g7_qtsvg_missing_is_broken_and_the_doctor_has_no_check():
    got = states(*world("full-24.04", "full-24.04+F13"), findings=doctor("F13"))
    py = got["python-pyqt6"]
    assert py.state is State.BROKEN and "PyQt6.QtSvg" in py.reason
    assert py.doctor_ok is None  # nothing to compare: the doctor never looks (G7)
    assert "All checks passed." in (DOCTOR / "F13.txt").read_text()


# ----------------------------------------------------------- other branches
def test_apt_ngspice_on_26_04_has_ivlng_but_no_ghdl_cm():
    got = states(*world("empty-26.04", "empty-26.04+apt-ngspice"), "26.04")["ngspice-nghdl"]
    assert got.state is State.WRONG_VARIANT
    assert "no ghdl.cm" in got.reason and "ivlng" not in got.reason
    assert "not installed" in got.reason and got.also == ()  # 45.2 is in range


def test_apt_ngspice_shadows_the_nghdl_symlink():
    fs, run = full()
    del fs.links["/usr/bin/ngspice"]
    fs.add("/usr/bin/ngspice")
    run.add(load_fixture(APT_24 / "dpkg_-S_usr_bin_ngspice.json"))
    got = states(fs, run)["ngspice-nghdl"]
    assert got.state is State.SHADOWED and "eSim itself still uses its build" in got.reason
    assert "(package ngspice)" in got.reason


def test_nghdl_build_missing_code_models_and_dir():
    fs, run = full()
    del fs.files[f"{NGHDL}/install_dir/lib/ngspice/ghdl.cm"]  # eval F12
    got = states(fs, run, findings=doctor("F12"))["ngspice-nghdl"]
    assert got.state is State.BROKEN and "ghdl.cm" in got.reason
    assert got.doctor_ok is False and not got.differs_from_doctor  # the doctor catches F12
    for name in list(fs.files):
        if name.startswith(f"{NGHDL}/install_dir/lib/ngspice/"):
            del fs.files[name]
    got = states(fs, run)["ngspice-nghdl"]
    assert got.state is State.BROKEN and "no code-model directory" in got.reason


def test_ngspice_46_is_too_new_and_kicad_min_is_per_release():
    fs, run = full()
    run.add(Result((f"{NGHDL}/install_dir/bin/ngspice", "--version"), 0, "** ngspice-46 : x\n", ""))
    run.add(Result(("/usr/bin/kicad-cli", "version"), 0, "8.0.1\n", ""))
    got = states(fs, run, release="24.04")
    assert got["ngspice-nghdl"].state is State.TOO_NEW
    assert got["kicad"].state is State.OUTDATED  # 24.04 needs 9
    assert states(fs, run, release="25.04")["kicad"].state is State.OK  # 25.04 needs 8
    assert states(fs, run, release=None)["kicad"].state is State.OK  # no release: no minimum


def test_iverilog_variants():
    fs, run = full()
    del fs.files[f"{NGHDL}/iverilog/lib/libvvp.so"]
    del fs.files[f"{NGHDL}/iverilog/lib/libvvp.so.1"]
    del fs.files[f"{NGHDL}/iverilog/lib/libvvp.so.1.14.0"]
    got = states(fs, run, findings=doctor("F5"))["iverilog"]
    assert got.state is State.WRONG_VARIANT and "--enable-libvvp" in got.reason
    assert ("libvvp", "no") in got.evidence.extra and not got.differs_from_doctor

    fs, run = full()
    vvp = f"{NGHDL}/iverilog/bin/vvp"
    run.add(Result(("env", f"LD_LIBRARY_PATH={NGHDL}/iverilog/lib", vvp, "-V"), 127, "", "boom\n"))
    got = states(fs, run)["iverilog"]
    assert got.state is State.BROKEN and "vvp at" in got.reason and "boom" in got.reason

    fs, run = full()
    del fs.files[vvp]
    got = states(fs, run)["iverilog"]
    assert got.state is State.BROKEN and "no vvp runtime" in got.reason


def test_iverilog_newer_than_tested_without_too_new_from():
    fs, run = full()
    iv = f"{NGHDL}/iverilog/bin/iverilog"
    run.add(Result((iv, "-V"), 0, "Icarus Verilog version 15.0 (devel)\n", ""))
    got = states(fs, run)["iverilog"]
    assert got.state is State.TOO_NEW and "newest tested (14.0)" in got.reason


def test_a_tool_that_does_not_run_is_broken():
    fs, run = full()
    run.add(Result(("/usr/bin/make", "--version"), 126, "", "/usr/bin/make: exec format error\n"))
    got = states(fs, run)["make"]
    assert got.state is State.BROKEN and "exec format error" in got.reason


def test_presence_tools_do_not_compare_versions():
    fs, run = full()
    run.add(Result(("/usr/bin/make", "--version"), 0, "weird make\n", ""))
    assert states(fs, run)["make"].state is State.OK


def test_missing_reason_names_where_it_looked():
    got = states(*world("empty-24.04"))
    assert "PATH (ngspice)" in got["ngspice-nghdl"].reason
    assert f"{HOME}/.esim/env/bin/python3" in got["python-pyqt6"].reason


def test_kicad_version_from_dpkg_when_kicad_cli_is_gone():
    fs, run = full()
    del fs.files["/usr/bin/kicad-cli"]
    got = states(fs, run)["kicad"]
    assert got.state is State.OK and got.evidence.version == "9.0.9"


def test_doctor_detail_is_kept():
    got = states(*full(), findings=doctor("H0"))
    assert any("ghdl" in line.lower() for line in got["ghdl"].doctor_detail)


def test_above_tested_with_series_wildcard():
    assert classifier._above_tested("46.1", "45.x") and not classifier._above_tested("45.9", "45.x")
    assert not classifier._above_tested("garbage", "45.x")


@pytest.mark.parametrize(
    ("version", "minimum", "release"),
    [("9.0.9", {"24.04": "9"}, "26.04"), ("1", "none", None)],
)
def test_min_for_edge_cases(version, minimum, release):
    from dataclasses import replace

    tool = replace(M.tools["kicad"], min_version=minimum)
    assert classifier._min_for(tool, release) is None
