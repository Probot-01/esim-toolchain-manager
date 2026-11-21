"""esim_locator: native 2.6 (real full-24.04 captures), a fake 2.5 tree, Flatpak-only,
snap, AppImage, nothing, and a config pointing at a deleted tree."""

from pathlib import Path

from corpus import ENV, HOME, world

from esimtm.esim_locator import (
    Issue,
    Status,
    ini_get,
    locate,
    parse_launcher,
    read_ini,
)
from esimtm.hostfs import FakeFS
from esimtm.runner import FakeRunner, Result

DATA = Path(__file__).resolve().parent / "data" / "locator"
NO_FLATPAK = Result(("flatpak", "info", "org.fossee.eSim"), 127, "", "flatpak: not found\n")


def runner(flatpak: Result = NO_FLATPAK) -> FakeRunner:
    return FakeRunner({flatpak.argv: flatpak})


def tree(fs: FakeFS, root: str, version: str | None = "2.6") -> None:
    fs.add(f"{root}/src/frontEnd/Application.py", "# eSim")
    if version is not None:
        fs.add(f"{root}/VERSION", version + "\n")


def config(fs: FakeFS, esim_home: str) -> None:
    fs.add(f"{HOME}/.esim/config.ini", f"[eSim]\neSim_HOME = {esim_home}\n")


def test_native_2_6_from_real_captures():
    fs, run = world("full-24.04")
    loc = locate(fs, run, ENV, expected_version="2.6")
    assert loc.status is Status.FOUND and loc.findings == ()
    assert loc.tree == "/home/esim/eSim" == loc.config_home == loc.launcher_home
    native = loc.active
    assert (native.kind, native.version, native.launcher) == ("native", "2.6", "/usr/bin/esim")
    assert native.python == loc.venv_python == "/home/esim/.esim/env/bin/python3"


def test_fake_2_5_tree_with_old_launcher():
    fs = FakeFS()
    tree(fs, f"{HOME}/eSim-2.5", "2.5")
    fs.add("/usr/bin/esim", (DATA / "esim-2.5-launcher.sh").read_text())
    loc = locate(fs, runner(), ENV, expected_version="2.6")
    assert loc.status is Status.FOUND
    assert loc.tree == f"{HOME}/eSim-2.5" and loc.active.version == "2.5"
    assert loc.active.python == "/home/esim/.esim/env/bin/python3"
    assert loc.has(Issue.VERSION_MISMATCH) and "eSim 2.5 found" in loc.findings[0].message


def test_flatpak_only():
    info = Result(
        ("flatpak", "info", "org.fossee.eSim"), 0, (DATA / "flatpak-info.txt").read_text(), ""
    )
    loc = locate(FakeFS(), runner(info), ENV)
    assert loc.status is Status.FOUND and loc.tree is None
    assert loc.active.kind == "flatpak" and loc.active.version == "2.6"
    assert loc.active.home.startswith("/home/esim/.local/share/flatpak/app/org.fossee.eSim")
    assert loc.venv_python == "/home/esim/.esim/env/bin/python3"  # default when nothing native


def test_flatpak_installed_but_app_absent():
    absent = Result(("flatpak", "info", "org.fossee.eSim"), 1, "", "error: not installed\n")
    assert locate(FakeFS(), runner(absent), ENV).status is Status.NO_ESIM


def test_nothing_found_from_real_empty_image():
    fs, run = world("empty-24.04")
    loc = locate(fs, run, ENV)
    assert loc.status is Status.NO_ESIM and loc.active is None and loc.installs == ()
    assert loc.findings == () and loc.config_home is None


def test_config_points_at_deleted_tree_only():
    fs = FakeFS()
    config(fs, "/home/esim/eSim-deleted")
    loc = locate(fs, runner(), ENV)
    assert loc.status is Status.ESIM_HOME_STALE
    (finding,) = loc.findings
    assert finding.issue is Issue.ESIM_HOME_STALE and finding.path == "/home/esim/eSim-deleted"


def test_stale_config_next_to_a_working_launcher_is_found_with_an_issue():
    # eval fault F9: config.ini -> deleted tree; eSim still runs from the launcher's tree.
    fs, run = world("full-24.04")
    config(fs, "/home/esim/eSim-old")
    loc = locate(fs, run, ENV, "2.6")
    assert loc.status is Status.FOUND and loc.tree == "/home/esim/eSim"
    assert [f.issue for f in loc.findings] == [Issue.ESIM_HOME_STALE]


def test_config_and_launcher_name_different_live_trees():
    fs, run = world("full-24.04")
    tree(fs, "/home/esim/eSim-dev")
    config(fs, "/home/esim/eSim-dev")
    loc = locate(fs, run, ENV, "2.6")
    assert loc.tree == "/home/esim/eSim"  # the launcher wins: eSim runs from there
    assert loc.has(Issue.HOME_MISMATCH) and loc.config_home == "/home/esim/eSim-dev"


def test_launcher_target_gone_falls_back_to_config_tree():
    fs = FakeFS()
    fs.add("/usr/bin/esim", 'exec "/x/py" "/gone/src/frontEnd/Application.py" "$@"\n')
    tree(fs, "/home/esim/eSim")
    config(fs, "/home/esim/eSim")
    loc = locate(fs, runner(), ENV)
    assert loc.tree == "/home/esim/eSim" and loc.has(Issue.LAUNCHER_TARGET_MISSING)


def test_tree_without_version_file():
    fs = FakeFS()
    tree(fs, "/home/esim/eSim", version=None)
    config(fs, "/home/esim/eSim")
    loc = locate(fs, runner(), ENV, "2.6")
    assert loc.active.version is None and loc.has(Issue.VERSION_UNREADABLE)


def test_snap_and_appimage():
    fs = FakeFS()
    fs.add("/snap/bin/esim")
    fs.add("/snap/esim/current/meta/snap.yaml", "name: esim\nversion: '0.1'\n")
    fs.add(f"{HOME}/Applications/eSim-2.6-x86_64.AppImage")
    fs.add(f"{HOME}/Downloads/notes.txt")
    loc = locate(fs, runner(), ENV)
    kinds = [(i.kind, i.version) for i in loc.installs]
    assert kinds == [("snap", "0.1"), ("appimage", None)]
    assert loc.installs[1].home.endswith("eSim-2.6-x86_64.AppImage")


def test_parse_launcher_forms():
    real = 'exec "/h/.esim/env/bin/python3" "/h/eSim/src/frontEnd/Application.py" "$@"'
    assert parse_launcher(real) == ("/h/.esim/env/bin/python3", "/h/eSim")
    assert parse_launcher("cd /t/src/frontEnd\npython3 Application.py\n") == ("python3", "/t")
    assert parse_launcher("cd /t/src/frontEnd\n") == (None, "/t")
    assert parse_launcher("#!/bin/sh\necho hi\n") == (None, None)


def test_ini_helpers_follow_esim_rules():
    fs = FakeFS({"/c.ini": "[NGHDL]\nRELEASE = %(NGHDL_HOME)s/release\nEMPTY =\n"})
    cfg = read_ini(fs, "/c.ini")
    assert ini_get(cfg, "NGHDL", "RELEASE") is None  # interpolation error is swallowed (G6)
    assert ini_get(cfg, "NGHDL", "EMPTY") is None
    assert ini_get(cfg, "NOPE", "X") is None and ini_get(None, "a", "b") is None
    assert read_ini(FakeFS({"/bad.ini": "no section header\n"}), "/bad.ini") is None
    assert read_ini(fs, "/missing.ini") is None


def test_defaults_do_not_crash_on_this_host():
    loc = locate(env={"HOME": "/nonexistent-esimtm-home", "PATH": ""})
    assert loc.status in Status
