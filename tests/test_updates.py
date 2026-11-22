"""esimtm check-updates and update (T9.1).

The apt answers are real `apt-cache policy` captures (tools/capture_fixtures.py
--policies): the four reference images, plus two variants made for this phase:
  full-24.04+kicad10-ppa  KiCad's 10.0 PPA added: apt's candidate is 10.0.8 (eval F7)
  full-24.04+ghdl-old     GHDL taken back to noble's 4.1.0+dfsg-0ubuntu2, so
                          noble-updates' 0ubuntu2.1 is a real update within the ceiling
Only the ceiling-in-the-middle and pinning cases use hand-written policy text,
and say so.
"""

import io
import json
from dataclasses import replace

import machines
import pytest
from corpus import ENV, FIXTURES, world
from test_cli import platform_of

from esimtm import classifier, cli, updates
from esimtm.log import ActionLog
from esimtm.manifest import load_manifest
from esimtm.planner import APT_UPDATE
from esimtm.platform import Support
from esimtm.runner import Result, load_fixture

MANIFEST = load_manifest()
KICAD10 = "full-24.04+kicad10-ppa"
GHDL_OLD = "full-24.04+ghdl-old"
GHDL_PINS = ("ghdl-llvm=4.1.0+dfsg-0ubuntu2.1", "ghdl-gcc=4.1.0+dfsg-0ubuntu2.1")


def host_for(fs, run, tmp_path, image="full-24.04", **kw):
    env = {**ENV, "ESIMTM_HOME": str(tmp_path / "tm")}
    kw.setdefault("width", 100)
    return cli.Host(fs, run, env, platform_of(image), **kw)


def call(host, *argv):
    out = io.StringIO()
    code = cli.main(list(argv), host, out)
    return code, out.getvalue()


def by_tool(doc):
    return {t["tool"]: t for t in doc["tools"]}


def policy_text(image, package):
    return load_fixture(FIXTURES / image / f"apt-cache_policy_{package}.json").stdout


# ------------------------------------------------------------ apt-cache policy
def test_parse_policy_installed_candidate_and_table():
    p = updates.parse_policy(policy_text(KICAD10, "kicad"), "kicad")
    assert p.installed == "9.0.9~ubuntu24.04.1" and p.candidate == "10.0.8~ubuntu24.04.1"
    assert [e.version for e in p.table] == [
        "10.0.8~ubuntu24.04.1",
        "9.0.9~ubuntu24.04.1",
        "7.0.11+dfsg-1build4",
    ]
    assert all(e.priority == 500 for e in p.table)
    installed = p.table[1]
    assert installed.sources[-1] == "100 /var/lib/dpkg/status" and installed.from_archive


def test_parse_policy_not_installed_and_unknown():
    p = updates.parse_policy(policy_text("full-24.04", "ngspice"), "ngspice")
    assert p.installed is None and p.candidate == "42+ds-3build1"
    assert updates.parse_policy("", "nosuch") is None
    two = policy_text("full-24.04", "make") + policy_text("full-24.04", "gcc")
    assert updates.parse_policy(two, "gcc").installed == "4:13.2.0-7ubuntu1"
    assert updates.parse_policy(two, "make").installed == "4.3-4.1build2"


@pytest.mark.parametrize(
    "debian, up",
    [
        ("4:13.2.0-7ubuntu1", "13.2.0"),
        ("9.0.9~ubuntu24.04.1", "9.0.9"),
        ("4.1.0+dfsg-0ubuntu2.1", "4.1.0"),
        ("5.020-1", "5.020"),
        ("42+ds-3build1", "42"),
    ],
)
def test_upstream(debian, up):
    assert updates.upstream(debian) == up


def test_beyond_tested_uses_too_new_from_then_tested_max():
    t = MANIFEST.tools
    assert classifier.beyond_tested(t["kicad"], "10.0.8")
    assert not classifier.beyond_tested(t["kicad"], "9.9.9")
    assert not classifier.beyond_tested(t["ngspice-nghdl"], "45.9")
    assert classifier.beyond_tested(t["ngspice-nghdl"], "46")
    assert classifier.beyond_tested(t["verilator"], "5.033")
    assert not classifier.beyond_tested(t["verilator"], "5.032")
    assert not classifier.beyond_tested(t["make"], "99")


# Hand-written (source lines shortened): a candidate past the ceiling with a newer
# version still within it, and one pinned away (-1).
MIXED = """kicad:
  Installed: 9.0.9~ubuntu24.04.1
  Candidate: 10.0.8~ubuntu24.04.1
  Version table:
     10.0.8~ubuntu24.04.1 500
        500 https://ppa.launchpadcontent.net/kicad/kicad-10.0-releases/ubuntu noble/main
     9.0.10~ubuntu24.04.1 500
        500 https://ppa.launchpadcontent.net/kicad/kicad-9.0-releases/ubuntu noble/main
     9.0.11~ubuntu24.04.1 -1
        -1 https://example.invalid/pinned-away noble/main amd64 Packages
 *** 9.0.9~ubuntu24.04.1 500
        500 https://ppa.launchpadcontent.net/kicad/kicad-9.0-releases/ubuntu noble/main
        100 /var/lib/dpkg/status
     7.0.11+dfsg-1build4 500
        500 http://archive.ubuntu.com/ubuntu noble/universe amd64 Packages
"""


def test_the_ceiling_picks_the_newest_tested_version_not_apts_candidate():
    p = updates.parse_policy(MIXED, "kicad")
    u = updates.decide_package(MANIFEST.tools["kicad"], p, allow_untested=False)
    assert u.target == "9.0.10~ubuntu24.04.1"  # not 10 (past 9.x), not 9.0.11 (pinned -1)
    assert u.newest == "10.0.8~ubuntu24.04.1" and u.beyond
    assert updates.decide_package(MANIFEST.tools["kicad"], p, True).target == p.candidate


def test_never_a_downgrade_and_never_a_dpkg_only_version():
    text = """make:
  Installed: 4.4-1
  Candidate: 4.4-1
  Version table:
     4.5-1 100
        100 /var/lib/dpkg/status
 *** 4.4-1 500
        500 http://archive.ubuntu.com/ubuntu noble/main amd64 Packages
     4.3-4.1build2 500
        500 http://archive.ubuntu.com/ubuntu noble/main amd64 Packages
"""
    u = updates.decide_package(MANIFEST.tools["make"], updates.parse_policy(text, "make"), False)
    assert u.target is None and u.newest is None


# --------------------------------------------------------------- check-updates
def test_check_updates_on_the_full_image(tmp_path):
    code, text = call(host_for(*world("full-24.04"), tmp_path), "check-updates")
    assert code == 0, text
    assert "6 up-to-date, 2 not-managed" in text
    code, doc = call(host_for(*world("full-24.04"), tmp_path), "--json", "check-updates")
    tools = by_tool(json.loads(doc))
    assert tools["kicad"]["installed"] == "9.0.9" and tools["kicad"]["tested_max"] == "9.x"
    assert tools["ngspice-nghdl"]["status"] == "not-managed"
    assert "install-nghdl.sh" in tools["iverilog"]["reason"]


def test_kicad_10_is_reported_beyond_tested_and_not_offered(tmp_path):
    host = host_for(*world("full-24.04", KICAD10), tmp_path)
    code, text = call(host, "--json", "check-updates")
    assert code == 0  # nothing esimtm would install
    kicad = by_tool(json.loads(text))["kicad"]
    assert kicad["status"] == "update-beyond-tested"
    assert kicad["newest"] == "10.0.8" and kicad["available"] is None
    assert all(p["target"] is None for p in kicad["packages"])


def test_a_real_ghdl_fix_is_an_update_within_the_ceiling(tmp_path):
    code, text = call(host_for(*world("full-24.04", GHDL_OLD), tmp_path), "--json", "check-updates")
    assert code == 1
    ghdl = by_tool(json.loads(text))["ghdl"]
    assert ghdl["status"] == "update-available"
    assert ghdl["available"] == "4.1.0+dfsg-0ubuntu2.1"  # same GHDL, a packaging fix
    assert [p["target"] for p in ghdl["packages"]] == ["4.1.0+dfsg-0ubuntu2.1"] * 2


def test_not_installed_on_the_analog_image(tmp_path):
    code, text = call(
        host_for(*world("analog-24.04"), tmp_path, "analog-24.04"), "--json", "check-updates"
    )
    tools = by_tool(json.loads(text))
    assert tools["gcc"]["status"] == "not-installed"
    assert tools["kicad"]["status"] == "up-to-date"


def test_an_unowned_binary_is_not_managed(tmp_path):
    code, text = call(host_for(*machines.f6(), tmp_path), "--json", "check-updates")
    verilator = by_tool(json.loads(text))["verilator"]
    assert verilator["status"] == "not-managed"
    assert "/usr/local/bin/verilator" in verilator["reason"]


def test_check_updates_is_logged(tmp_path):
    host = host_for(*world("full-24.04", GHDL_OLD), tmp_path)
    call(host, "check-updates")
    (record,) = ActionLog(tmp_path / "tm").read()
    assert record["command"] == "check-updates" and record["updates"]["ghdl"] == "update-available"


def test_refresh_runs_apt_get_update_first(tmp_path):
    fs, run = world("full-24.04")
    run.add(Result(APT_UPDATE, 0, "Reading package lists...\n", ""))
    code, _ = call(host_for(fs, run, tmp_path), "check-updates", "--refresh")
    assert code == 0 and run.calls[0] == APT_UPDATE


# ------------------------------------------------------------------- update
def test_update_installs_exactly_the_pinned_versions(tmp_path):
    fs, run = world("full-24.04", GHDL_OLD)
    command = updates.update_command(GHDL_PINS)
    run.add(Result(command, 0, "Setting up ghdl-llvm (4.1.0+dfsg-0ubuntu2.1) ...\n", ""))
    code, text = call(host_for(fs, run, tmp_path), "update", "--yes")
    assert code == 0, text
    assert [c for c in run.calls if "apt-get" in c] == [command]
    assert "--only-upgrade" in command
    assert "ghdl: OK 4.1.0" in text
    record = ActionLog(tmp_path / "tm").read()[-1]
    assert record["command"] == "update" and record["ran"] == [
        {"tool": "ghdl", "pins": list(GHDL_PINS)}
    ]


def test_update_holds_back_kicad_10_without_allow_untested(tmp_path):
    fs, run = world("full-24.04", KICAD10)
    code, text = call(host_for(fs, run, tmp_path), "update", "--yes")
    assert code == 0 and "Nothing to update within the tested maximum." in text
    assert not [c for c in run.calls if "apt-get" in c]


def test_allow_untested_offers_kicad_10(tmp_path):
    fs, run = world("full-24.04", KICAD10)
    code, text = call(host_for(fs, run, tmp_path), "update", "--allow-untested", "--dry-run")
    assert code == 0
    assert "'kicad=10.0.8~ubuntu24.04.1'" in text and "'kicad-symbols=10.0.8~ubuntu24.04.1'" in text
    assert not [c for c in run.calls if "apt-get" in c]


def test_a_failed_apt_step_exits_3(tmp_path):
    fs, run = world("full-24.04", GHDL_OLD)
    command = updates.update_command(GHDL_PINS)
    run.add(Result(command, 100, "", "E: Version '4.1.0+dfsg-0ubuntu2.1' was not found\n"))
    code, text = call(host_for(fs, run, tmp_path), "--json", "update", "--yes")
    doc = json.loads(text)
    assert code == 3 and doc["failed"]["tool"] == "ghdl" and doc["ran"] == []


def test_a_tool_broken_after_the_update_gets_the_way_back(tmp_path, monkeypatch, capsys):
    fs, run = world("full-24.04", GHDL_OLD)
    run.add(Result(updates.update_command(GHDL_PINS), 0, "", ""))
    host = host_for(fs, run, tmp_path)
    real = cli.take_snapshot
    calls = []

    def snapshot(manifest, h, with_doctor):
        snap = real(manifest, h, with_doctor)
        calls.append(1)
        if len(calls) == 2:  # after the update: pretend GHDL can no longer compile
            g = snap.states["ghdl"]
            snap.states["ghdl"] = replace(g, state=classifier.State.BROKEN)
        return snap

    monkeypatch.setattr(cli, "take_snapshot", snapshot)
    code, text = call(host, "update", "--yes")
    assert code == 1
    assert "ghdl is not healthy after the update" in text
    assert "--allow-downgrades ghdl-llvm=4.1.0+dfsg-0ubuntu2 ghdl-gcc=4.1.0+dfsg-0ubuntu2" in text


@pytest.mark.parametrize("case", ["no-tty", "declined", "root", "unsupported"])
def test_update_refusals_change_nothing(tmp_path, case):
    fs, run = world("full-24.04", GHDL_OLD)
    host = host_for(fs, run, tmp_path, tty=case == "declined")
    if case == "root":
        host = replace(host, platform=replace(host.platform, root=True))
    if case == "unsupported":
        host = replace(host, platform=replace(host.platform, support=Support.DETECT_ONLY))
    argv = ["update"] + (["--yes"] if case in ("root", "unsupported") else [])
    if case == "declined":
        saved = updates.run
        updates.run = lambda *a, **k: saved(*a, ask=lambda q: "no", **k)
        try:
            code, _ = call(host, *argv)
        finally:
            updates.run = saved
    else:
        code, _ = call(host, *argv)
    assert code == 4
    assert not [c for c in run.calls if "apt-get" in c]
