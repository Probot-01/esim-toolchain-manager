"""planner: plans for recorded and composed machines, golden text and JSON.

Golden plans: tests/golden/plan/<case>.<profile>.{txt,json}. Regenerate with
    ESIMTM_UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_planner.py
Download sizes come from real `apt-get install --print-uris` captures
(tools/capture_fixtures.py --plan-sizes).
"""

import io
import json
import os
from pathlib import Path

import machines
import pytest
from corpus import ENV, world
from test_cli import platform_of

from esimtm import cli, planner
from esimtm.classifier import State
from esimtm.manifest import ManifestError, load_manifest
from esimtm.planner import APT_UPDATE, Kind, apt_install, apt_packages, human_size, kicad_ppa

GOLDEN = Path(__file__).resolve().parent / "golden" / "plan"
DATA = Path(__file__).resolve().parent / "data" / "manifests"
UPDATE = os.environ.get("ESIMTM_UPDATE_GOLDEN") == "1"
M = load_manifest()


def host(fs, run, tmp_path, image="empty-24.04"):
    env = {**ENV, "ESIMTM_HOME": str(tmp_path / "log")}
    return cli.Host(fs, run, env, platform_of(image), width=100)


def plan_for(fs, run, tmp_path, profile, image="empty-24.04", esim_home=None):
    h = host(fs, run, tmp_path, image)
    snap = cli.take_snapshot(M, h, with_doctor=False)
    from esimtm.installer import build_plan

    return build_plan(M, h, snap, profile, esim_home)


def run_plan_cli(fs, run, tmp_path, argv, image="empty-24.04"):
    out = io.StringIO()
    code = cli.main(argv, host(fs, run, tmp_path, image), out)
    return code, out.getvalue()


def check_golden(name, text):
    path = GOLDEN / name
    if UPDATE:
        GOLDEN.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing golden {name}: run with ESIMTM_UPDATE_GOLDEN=1"
    assert text == path.read_text(encoding="utf-8"), f"{name} differs"


# (case, machine, image, profile, esim tree given)
GOLDEN_CASES = [
    ("empty-24.04", lambda: world("empty-24.04"), "empty-24.04", "analog", True),
    ("empty-24.04", lambda: world("empty-24.04"), "empty-24.04", "full", True),
    ("empty-24.04-no-tree", lambda: world("empty-24.04"), "empty-24.04", "full", False),
    ("empty-26.04", lambda: world("empty-26.04"), "empty-26.04", "full", True),
    ("full-24.04", lambda: world("full-24.04"), "full-24.04", "full", False),
    *[(name, fn, "full-24.04", "full", False) for name, fn in machines.FAULTS.items()],
]


@pytest.mark.parametrize(("case", "machine", "image", "profile", "tree"), GOLDEN_CASES,
                         ids=[f"{c[0]}-{c[3]}" for c in GOLDEN_CASES])  # fmt: skip
def test_golden_plans(case, machine, image, profile, tree, tmp_path):
    fs, run = machine()
    argv = ["plan", "--profile", profile]
    if tree:
        machines.with_esim_tree(fs)
        argv += ["--esim-home", machines.TREE]
    code, text = run_plan_cli(fs, run, tmp_path, argv, image)
    assert code == 0
    check_golden(f"{case}.{profile}.txt", text)
    code, js = run_plan_cli(fs, run, tmp_path, ["--json", *argv], image)
    assert json.loads(js)["schema_version"] == 1
    check_golden(f"{case}.{profile}.json", js)


def test_empty_system_gets_a_full_ordered_plan(tmp_path):
    fs, run = world("empty-24.04")
    machines.with_esim_tree(fs)
    plan = plan_for(fs, run, tmp_path, "full", esim_home=machines.TREE)
    tools = [t for a in plan.actions for t in a.tools]
    assert set(tools) == set(M.tools) and plan.held == ()
    order = list(M.install_order)
    positions = {t: i for i, a in enumerate(plan.actions) for t in a.tools}
    for name in M.tools:  # every dependency is installed before the tool that needs it
        for dep in M.tools[name].depends_on:
            assert positions[dep] <= positions[name], (dep, name)
    assert [a.backend for a in plan.actions][-1] == "delegate"  # ngspice + iverilog, once
    assert plan.actions[-1].tools == ("iverilog", "ngspice-nghdl")
    assert plan.actions[-1].commands == (planner.DELEGATE_SCRIPT,)
    assert plan.actions[-1].cwd == f"{machines.TREE}/nghdl"
    assert plan.needs_update and plan.needs_sudo and plan.needs_network
    assert order.index("gcc") < order.index("ghdl")


def test_analog_on_empty_pulls_in_the_build_dependencies(tmp_path):
    fs, run = world("empty-24.04")
    machines.with_esim_tree(fs)
    plan = plan_for(fs, run, tmp_path, "analog", esim_home=machines.TREE)
    tools = {t for a in plan.actions for t in a.tools}
    assert {"kicad", "ngspice-nghdl", "make", "gcc", "verilator", "ghdl", "iverilog"} == tools
    assert "python-pyqt6" not in tools


def test_healthy_system_gets_an_empty_plan(tmp_path):
    fs, run = world("full-24.04")
    for profile in ("analog", "digital", "full"):
        plan = plan_for(fs, run, tmp_path, profile, "full-24.04")
        assert plan.actions == () and plan.held == () and not plan.needs_update
    code, text = run_plan_cli(fs, run, tmp_path, ["plan", "--profile", "full"], "full-24.04")
    assert "Nothing to do" in text


def test_analog_ignores_a_broken_digital_tool(tmp_path):
    fs, run = machines.f3()  # mcode GHDL breaks only the nghdl flow
    assert plan_for(fs, run, tmp_path, "analog", "full-24.04").actions == ()
    assert plan_for(fs, run, tmp_path, "digital", "full-24.04").actions[0].tools == ("ghdl",)


def test_kicad_10_needs_approval_and_gets_no_action(tmp_path):
    fs, run = machines.kicad10()
    plan = plan_for(fs, run, tmp_path, "full", "full-24.04")
    assert plan.actions == ()
    (held,) = plan.held
    assert held.kind is Kind.APPROVAL and held.tools == ("kicad",)
    assert held.reason.startswith("TOO_NEW: needs your approval to downgrade")


def test_manifest_cycle_is_refused_before_planning():
    with pytest.raises(ManifestError, match="cycle"):
        load_manifest(DATA / "broken-dependency-cycle.toml")


def test_fault_plans(tmp_path):
    def plan(name):
        fs, run = machines.FAULTS[name]()
        return plan_for(fs, run, tmp_path, "full", "full-24.04")

    f2 = plan("F2")  # unowned /usr/local/bin/ghdl: suggest, never delete
    assert f2.actions == () and f2.held[0].kind is Kind.MANUAL
    assert "/usr/local/bin/ghdl is not from any package" in f2.held[0].reason
    (f3,) = plan("F3").actions
    assert f3.kind is Kind.SWITCH_VARIANT and f3.purge == ("ghdl", "ghdl-mcode")
    assert f3.packages == ("ghdl-llvm",) and f3.fallback == ("ghdl-gcc",)
    (f4,) = plan("F4").actions
    assert f4.kind is Kind.REINSTALL and f4.packages == ("ghdl-gcc",)
    (f5,) = plan("F5").actions  # the image's eSim tree has install-nghdl.sh: rebuild Icarus
    assert f5.kind is Kind.SWITCH_VARIANT and f5.backend == "delegate"
    assert f5.tools == ("iverilog",)
    fs, run = machines.FAULTS["F5"]()
    del fs.files[f"{machines.TREE}/nghdl/install-nghdl.sh"]  # no installer: a manual step
    f5_held = plan_for(fs, run, tmp_path, "full", "full-24.04")
    assert f5_held.held[0].tools == ("iverilog",) and "no eSim tree" in f5_held.held[0].reason
    f6 = plan("F6")
    assert f6.actions == () and f6.held[0].tools == ("verilator",)
    assert "/usr/local/bin/verilator" in f6.held[0].reason
    (f8,) = plan("F8").actions
    assert f8.kind is Kind.FIX_PATH and f8.backend == "config"
    assert (f8.edit.section, f8.edit.key, f8.edit.value) == (
        "NGHDL",
        "NGHDL_HOME",
        f"{machines.NGHDL}",
    )
    assert f8.after[0] == planner.apt_purge(("ngspice",))
    assert f8.after[1][-1] == "/usr/bin/ngspice" and f8.needs_sudo and not f8.needs_network
    (f11,) = plan("F11").actions  # rebuilt from the image's eSim tree (held without it:
    assert f11.backend == "delegate" and "ngspice-nghdl" in f11.tools  # see the next test)
    (f13,) = plan("F13").actions
    assert f13.kind is Kind.REINSTALL and "python3-pyqt6.qtsvg" in f13.packages
    assert f13.venv is None
    (f15,) = plan("F15").actions
    assert f15.tools == ("make",) and f15.packages == ("make",)


def test_fault_rebuilds_use_the_tree_when_found(tmp_path):
    fs, run = machines.f11()
    # the image has ~/eSim/nghdl/install-nghdl.sh (fixture ls); without it, nothing to rebuild with
    del fs.files[f"{machines.TREE}/nghdl/install-nghdl.sh"]
    plan = plan_for(fs, run, tmp_path, "full", "full-24.04", esim_home=None)
    assert plan.held
    machines.with_esim_tree(fs)
    plan = plan_for(fs, run, tmp_path, "full", "full-24.04")
    (action,) = plan.actions
    assert action.backend == "delegate" and action.kind is Kind.REINSTALL


def test_unknown_profile_and_release_without_packages(tmp_path):
    fs, run = world("empty-24.04")
    with pytest.raises(KeyError, match="unknown profile"):
        plan_for(fs, run, tmp_path, "nope")
    h = host(fs, run, tmp_path)
    snap = cli.take_snapshot(M, h, with_doctor=False)
    plan = planner.make_plan(M, snap.states, snap.observations, snap.location, "digital", "25.04")
    held = {a.tools[0]: a for a in plan.held}
    assert "no packages for Ubuntu 25.04" in held["make"].reason
    assert all(a.download == "unknown" for a in plan.actions)  # no runner: sizes unknown


def test_shadowed_and_unknown_version_are_manual(tmp_path):
    from esimtm.classifier import Evidence, ToolState

    ctx = planner._Ctx(M, {}, {}, "24.04", None, "/home/esim", None, lambda p: "?")
    for state in (State.SHADOWED, State.UNKNOWN_VERSION):
        action = planner.action_for(ctx, ToolState("verilator", state, "r", Evidence(path="/x")))
        assert action.kind is Kind.MANUAL and not action.automatic
    assert planner.action_for(ctx, ToolState("make", State.OK, "r", Evidence())) is None


def test_package_helpers():
    assert apt_packages(M.tools["kicad"], "24.04")[0] == "kicad"
    assert apt_packages(M.tools["kicad"], "25.04") is None
    assert kicad_ppa(M.tools["kicad"], "24.04") == "ppa:kicad/kicad-9.0-releases"
    assert kicad_ppa(M.tools["kicad"], "26.04") is None
    assert apt_packages(M.tools["ghdl"], "23.04") == ("ghdl-llvm",)  # the preferred backend
    assert apt_install(("a",))[-1] == "a" and APT_UPDATE[-1] == "update"
    assert [human_size(n) for n in (0, 999, 1500, 2_500_000, 3e12)] == [
        "nothing to download", "999 B", "1.5 kB", "2.5 MB", "3000.0 GB",
    ]  # fmt: skip


def test_size_is_unknown_when_apt_fails():
    from esimtm.runner import FakeRunner, Result

    argv = ("apt-get", "install", "--print-uris", "-qq", "--no-install-recommends", "x")
    run = FakeRunner({argv: Result(argv, 100, "", "E: Unable to locate package x\n")})
    assert planner.print_uris_size(run)(("x",)) == "unknown"


def test_merge_keeps_a_single_delegate_untouched():
    a = planner.Action(Kind.INSTALL, ("make",), "apt", "r")
    d = planner.Action(Kind.INSTALL, ("iverilog",), "delegate", "r")
    assert planner._merge_delegates([a, d]) == [a, d]


def test_apt_package_sets_cover_every_apt_list_the_planner_sizes():
    sets = planner.apt_package_sets(M, "24.04")
    assert ("make",) in sets and ("ghdl-llvm",) in sets and ("ghdl-gcc",) in sets
    assert any("python3-pyqt6.qtsvg" in s and "python3-full" not in s for s in sets)
    assert len(sets) == len(set(sets))


def test_a_venv_missing_hdlparse_is_broken_and_repaired_with_its_pip_pin(tmp_path):
    # held-out fault HO5, recorded: hdlparse uninstalled from the eSim venv. NgVeri imports
    # it at module level (src/maker/ModelGeneration.py:51); install-eSim.sh pip-installs it.
    fs, run = world("full-24.04", "full-24.04+HO5")
    host = cli.Host(fs, run, ENV, platform_of("full-24.04"))
    snap = cli.take_snapshot(M, host, with_doctor=False)
    py = snap.states["python-pyqt6"]
    assert py.state is State.BROKEN and "hdlparse" in py.reason
    plan = plan_for(fs, run, tmp_path, "full", "full-24.04")
    (action,) = plan.actions
    pin = M.tools["python-pyqt6"].get("pip_module_pins")["hdlparse"]
    assert action.tools == ("python-pyqt6",) and action.pip == (pin,)
    assert action.packages == ()  # PyQt6 itself imports fine: no apt reinstall
