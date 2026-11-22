"""flows: per-flow readiness from tool states (plan C4), and the manifest's [flows] table."""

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
    return {f.name: f for f in flows.readiness(M.flows, snap.states)}


def test_manifest_flows_cover_the_oracle_flows():
    assert ORACLE_FLOWS <= set(M.flows) and set(M.flows) - ORACLE_FLOWS == {"verifier"}
    assert M.flows["nghdl"] == ("ngspice-nghdl", "ghdl", "make", "gcc")


def test_healthy_machine_every_flow_ready(tmp_path):
    got = ready(lambda: world("full-24.04"), tmp_path)
    assert all(f.ready and f.blocked_by == () for f in got.values())


@pytest.mark.parametrize(
    ("fault", "not_ready"),
    [
        ("F3", {"nghdl"}),  # mcode GHDL breaks only NGHDL (the oracle agrees)
        ("F13", {"gui"}),
        ("F15", {"nghdl", "ngveri"}),  # make removed (the oracle: nghdl, ngveri)
        ("F5", {"dcosim", "verifier"}),
    ],
)
def test_faults_block_the_right_flows(tmp_path, fault, not_ready):
    got = ready(machines.FAULTS[fault], tmp_path)
    assert {n for n, f in got.items() if not f.ready} == not_ready


def test_reason_names_the_blocking_tools(tmp_path):
    got = ready(machines.f8, tmp_path)
    assert not got["simulation"].ready
    assert got["simulation"].reason == "ngspice-nghdl is WRONG_VARIANT"
    assert got["simulation"].blocked_by == ("ngspice-nghdl",)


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
