"""flows: per-flow readiness from tool states and components (plan C4), and [flows].

Each expectation below is the oracle's verdict for that fault (eval/oracle_truth.json),
except the Verilog Verifier, which the oracle does not run.
"""

import io
import json

import machines
import pytest
from corpus import world
from test_cli import host_for

from esimtm import cli, flows
from esimtm.manifest import ManifestError, load_manifest, loads

M = load_manifest()
ORACLE_FLOWS = {"simulation", "nghdl", "dcosim", "ngveri", "kicad", "gui"}


def ready(machine, tmp_path):
    fs, run = machine()
    h = cli.Host(
        fs, run, host_for("full-24.04", tmp_path).env, host_for("full-24.04", tmp_path).platform
    )
    snap = cli.take_snapshot(M, h, with_doctor=False)
    return {f.name: f for f in cli._flows(snap)}  # as status computes it


def test_manifest_flows_cover_the_oracle_flows():
    assert ORACLE_FLOWS <= set(M.flows) and set(M.flows) - ORACLE_FLOWS == {"verifier"}
    assert M.flows["nghdl"] == ("ngspice-nghdl:binary", "ngspice-nghdl:ghdl.cm", "ghdl",
                                "make", "gcc")  # fmt: skip
    assert "ngspice-nghdl" not in flows.flow_tools(M.flows["ngveri"])  # NgVeri runs no ngspice
    for entries in M.flows.values():
        for tool, component in map(flows.split, entries):
            assert component is None or component in flows.COMPONENTS[tool]


def test_healthy_machine_every_flow_ready(tmp_path):
    got = ready(lambda: world("full-24.04"), tmp_path)
    assert all(f.ready and f.blocked_by == () for f in got.values())


@pytest.mark.parametrize(
    ("fault", "not_ready"),
    [
        ("F3", {"nghdl"}),  # mcode GHDL breaks only NGHDL (the oracle agrees)
        ("F13", {"gui"}),  # QtSvg missing: the GUI, not NgVeri's pip packages
        ("F15", {"nghdl", "ngveri"}),  # make removed (the oracle: nghdl, ngveri)
        ("F5", {"dcosim"}),  # no libvvp: d_cosim only; the Verifier needs iverilog and vvp
        ("F1", {"simulation", "nghdl", "dcosim"}),  # ngspice gone; NgVeri never runs it
        ("F11", {"dcosim"}),  # truncated ivlng: d_cosim only
        ("F12", {"nghdl"}),  # ghdl.cm deleted: NGHDL only
    ],
)
def test_faults_block_the_right_flows(tmp_path, fault, not_ready):
    got = ready(machines.FAULTS[fault], tmp_path)
    assert {n for n, f in got.items() if not f.ready} == not_ready


def test_reason_names_the_blocking_tool_and_component(tmp_path):
    # F8: apt's ngspice runs instead of eSim's build. A plain simulation still works
    # (the oracle agrees); NGHDL and d_cosim need the code models apt's lacks.
    got = ready(machines.f8, tmp_path)
    assert got["simulation"].ready
    assert got["nghdl"].blocked_by == ("ngspice-nghdl",)
    assert got["nghdl"].reason.startswith("ngspice-nghdl is WRONG_VARIANT (ghdl.cm, ivlng)")
    assert not got["dcosim"].ready and not got["ngveri"].ready  # ngveri: the config


def test_a_venv_missing_hdlparse_blocks_only_ngveri(tmp_path):
    # held-out HO5 (recorded): NgVeri imports hdlparse (ModelGeneration.py:51); the GUI does not
    got = ready(lambda: world("full-24.04", "full-24.04+HO5"), tmp_path)
    assert {n for n, f in got.items() if not f.ready} == {"ngveri"}
    assert "python-pyqt6 is BROKEN (pip)" in got["ngveri"].reason


def test_a_problem_that_cannot_be_placed_blocks_every_flow_of_the_tool():
    from esimtm.classifier import Evidence, State, ToolState

    state = ToolState("ngspice-nghdl", State.MISSING, "gone", Evidence())
    assert flows.bad_components("ngspice-nghdl", state) is None
    broken = ToolState("ghdl", State.BROKEN, "x", Evidence())
    assert flows.bad_components("ghdl", broken) is None


def test_status_text_and_json_show_flows(tmp_path):
    out = io.StringIO()
    cli.main(["status"], host_for("F3", tmp_path), out)
    assert "NGHDL (GHDL) VHDL co-simulation  NOT READY: ghdl is WRONG_VARIANT" in out.getvalue()
    out = io.StringIO()
    cli.main(["--json", "status"], host_for("F3", tmp_path), out)
    doc = {f["flow"]: f for f in json.loads(out.getvalue())["flows"]}
    assert doc["nghdl"]["ready"] is False and doc["nghdl"]["blocked_by"] == ["ghdl"]
    assert doc["simulation"]["ready"] is True


def test_render_empty_and_manifest_validation():
    assert flows.render([]) == []
    base = 'schema = 0\n[esim]\nversion = "2.6"\ncommit = "x"\nubuntu_supported = []\n'
    tool = ('[tools.a]\ndescription = "a"\nbinaries = ["a"]\nversion_cmd = ["a"]\n'
            'version_regex = "(a)"\ninstall_backend = "apt"\ndepends_on = []\n'
            'limit_sources = { check = "esimtm-choice" }\n')  # fmt: skip
    with pytest.raises(ManifestError, match=r"flows.x names unknown tool"):
        loads(base + '[flows]\nx = ["nope"]\n' + tool)
    with pytest.raises(ManifestError, match=r"\[flows\] must be a table"):
        loads(base.replace("schema = 0\n", "schema = 0\nflows = 1\n") + tool)
    assert loads(base + tool).flows == {}


def _check(name, tool, ok=True):
    from esimtm.verify import CheckResult

    return CheckResult(name, tool, ok, "" if ok else "fails")


def test_an_ngspice_whose_components_all_pass_the_checks_blocks_no_flow():
    # held-out HO1 (a moved NGHDL build): WRONG_VARIANT by provenance, but it simulates
    # and loads ghdl.cm and ivlng; the stale NGHDL_HOME is a config finding instead
    from types import SimpleNamespace

    from esimtm.classifier import Evidence, State, ToolState

    state = ToolState("ngspice-nghdl", State.WRONG_VARIANT, "not the NGHDL build", Evidence())
    models = ("ghdl.cm", "ivlng.so", "ivlng.vpi")
    obs = SimpleNamespace(facts={"code_models": models, "damaged": ()})
    passed = (_check("ngspice", "ngspice-nghdl"), _check("codemodels", "ngspice-nghdl"))
    assert flows.bad_components("ngspice-nghdl", state, obs, passed) == frozenset()
    assert flows.bad_components("ngspice-nghdl", state, obs, ()) is None  # not exercised
    got = flows.readiness(M.flows, {"ngspice-nghdl": state}, None, {"ngspice-nghdl": obs}, passed)
    assert all(f.ready for f in got)


def test_the_python_check_failing_on_hdlparse_does_not_block_the_gui():
    # held-out HO5 with --deep: check_python reuses the probe imports, so it fails on hdlparse
    from types import SimpleNamespace

    from esimtm.classifier import Evidence, State, ToolState
    from esimtm.runner import Result

    state = ToolState("python-pyqt6", State.BROKEN, "cannot import hdlparse", Evidence())
    imports = {"PyQt6.QtWidgets": Result(("p",), 0, "", ""), "hdlparse": Result(("p",), 1, "", "x")}
    obs = SimpleNamespace(facts={"imports": imports})
    failed = (_check("python", "python-pyqt6", ok=False),)
    assert flows.bad_components("python-pyqt6", state, obs, failed) == {"pip"}
