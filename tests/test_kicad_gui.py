"""verify kicad-gui (optional, --gui): eeschema opens a schematic under Xvfb, and eSim's
symbol libraries resolve for the KiCad that runs.

The answers of xvfb-run below are what the real runs printed in esimtm/full-24.04
(healthy, F14) and with F7's KiCad 10 (docs/check-changes.md); the user's KiCad
settings are a sym-lib-table written under a temporary HOME.
"""

import io
import json

import pytest
from check_fakes import CheckRunner
from corpus import world
from test_verify import observe

from esimtm import cli, verify
from esimtm.runner import Result

ESIM = "/home/esim/.esim/kicad_static"
TABLE = f"""(sym_lib_table
  (lib (name "4xxx")(type "KiCad")(uri "${{KICAD6_SYMBOL_DIR}}/4xxx.kicad_sym"))
  (lib (name "pspice")(type "KiCad")(uri "${{KICAD6_SYMBOL_DIR}}/pspice.kicad_sym"))
  (lib (name "eSim_Analog")(type "KiCad")(uri "{ESIM}/eSim_Analog.kicad_sym"))
  (lib (name "eSim_Power")(type "KiCad")(uri "{ESIM}/eSim_Power.kicad_sym"))
  (lib (name "eSim_PSpice")(type "Legacy")(uri "{ESIM}/legacy/eSim_PSpice.lib"))
)
"""
OPENED = "WINDOW eeschema\nWINDOW one_resistor — Schematic Editor\nSECONDS 3\n"


class GuiRunner(CheckRunner):
    def __init__(self, base, gui=(0, OPENED), version="9.0.9"):
        super().__init__(base)
        self.gui, self.version, self.gui_argv = gui, version, None

    def run(self, argv, timeout=None, env=None, cwd=None):
        argv = tuple(str(a) for a in argv)
        if argv[0] == "env" and argv[-1] == "version" and argv[-2].endswith("kicad-cli"):
            assert argv[1].startswith("KICAD_CONFIG_HOME=")  # never the user's settings
            return Result(argv, 0, self.version + "\n", "")
        if argv[0] == "env" and "kicad_gui.sh" in argv:
            self.gui_argv = argv
            rc, out = self.gui
            return Result(argv, rc, out, "")
        return super().run(argv, timeout, env, cwd)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("KICAD6_SYMBOL_DIR", raising=False)
    cfg = tmp_path / "home" / ".config" / "kicad" / "9.0"
    cfg.mkdir(parents=True)
    (cfg / "sym-lib-table").write_text(TABLE)
    return cfg


def machine(xvfb=True, esim_files=True):
    fs, run = world("full-24.04")
    fs.add("/usr/bin/eeschema")
    if xvfb:
        fs.add("/usr/bin/xvfb-run")
        fs.add("/usr/bin/xwininfo")
    if esim_files:
        for name in ("eSim_Analog.kicad_sym", "eSim_Power.kicad_sym", "legacy/eSim_PSpice.lib"):
            fs.add(f"{ESIM}/{name}")
    return fs, run


def gui_result(fs, run, **kw):
    runner = GuiRunner(run, **kw)
    got = verify.run_checks(observe(fs, runner), runner, fs, ["kicad"], lambda: 0.0,
                            optional=("kicad-gui",))  # fmt: skip
    return {r.name: r for r in got}["kicad-gui"], runner


def test_resolve_uri_as_kicad_does(monkeypatch):
    assert verify.resolve_uri("${KICAD6_SYMBOL_DIR}/x.kicad_sym", {}) == (
        "/usr/share/kicad/symbols/x.kicad_sym"
    )  # F14's dialog: '/usr/share/kicad/symbols/eSim_Analog.kicad_sym' not found
    assert verify.resolve_uri("${KICAD9_SYMBOL_DIR}/x", {"KICAD9_SYMBOL_DIR": "/k"}) == "/k/x"
    assert verify.resolve_uri("${NOPE}/x", {}) == "${NOPE}/x"


def test_not_run_unless_asked():
    assert "kicad-gui" not in [n for n, _, _ in verify.CHECKS]
    fs, run = machine()
    runner = GuiRunner(run)
    names = [r.name for r in verify.run_checks(observe(fs, runner), runner, fs, None, lambda: 0.0)]
    assert "kicad-gui" not in names and runner.gui_argv is None


def test_the_default_kicad_check_also_keeps_kicad_cli_off_the_users_settings():
    # a real run showed kicad-cli rewriting ~/.config/kicad/9.0/kicad_common.json
    fs, run = machine()
    runner = GuiRunner(run)
    (r,) = verify.run_checks(observe(fs, runner), runner, fs, ["kicad"], lambda: 0.0)
    assert r.ok and r.command[0] == "env" and r.command[1].startswith("KICAD_CONFIG_HOME=")
    assert "esimtm-verify-kicad-" in r.command[1]  # inside the check's own temporary directory


def test_healthy_passes_and_never_touches_the_users_settings(home):
    before = (home / "sym-lib-table").read_text()
    r, runner = gui_result(*machine())
    assert r.ok and r.ran, r.message
    assert r.message == (
        "eeschema 9.0.9 opened a schematic under Xvfb; 3 eSim symbol libraries resolve"
    )
    cfg = next(a for a in runner.gui_argv if a.startswith("KICAD_CONFIG_HOME="))
    assert str(home.parent) not in cfg  # a throwaway copy, not ~/.config/kicad
    assert runner.gui_argv[-3:] == ("/usr/bin/eeschema", "one_resistor.kicad_sch", "20")
    assert (home / "sym-lib-table").read_text() == before
    assert sorted(p.name for p in home.iterdir()) == ["sym-lib-table"]  # no kicad_common.json


def test_F14_an_eSim_row_KiCad_cannot_resolve_fails(home):
    (home / "sym-lib-table").write_text(TABLE.replace(
        f"{ESIM}/eSim_Analog.kicad_sym", "${KICAD6_SYMBOL_DIR}/eSim_Analog.kicad_sym"))
    r, _ = gui_result(*machine())
    assert not r.ok and r.ran
    assert r.message == ("eSim symbol libraries KiCad cannot find: eSim_Analog:"
                         " /usr/share/kicad/symbols/eSim_Analog.kicad_sym")  # fmt: skip


def test_missing_kicad_libraries_are_not_esims_problem(home):
    # a healthy eSim install names pspice and MCU_ST_STM32L4+, which KiCad 9.0.9 lacks
    r, _ = gui_result(*machine())
    assert r.ok


def test_F7_a_kicad_series_without_esims_table_fails(home):
    r, _ = gui_result(*machine(), version="10.0.8",
                      gui=(3, "WINDOW KiCad Setup\nWINDOW eeschema\nWINDOW untitled [Unsaved]"
                              " — Schematic Editor\nSECONDS 20\n"))  # fmt: skip
    assert not r.ok
    assert "KiCad 10.0.8 has no symbol library table" in r.message
    assert "first-run setup without eSim's libraries" in r.message
    assert "no editor window for the schematic within 20 s (windows: KiCad Setup" in r.message


def test_eeschema_crashing_fails(home):
    r, _ = gui_result(*machine(), gui=(4, "EXITED 139\nSegmentation fault\n"))
    assert not r.ok and "eeschema exited while opening a schematic" in r.message


def test_skipped_without_xvfb(home):
    r, runner = gui_result(*machine(xvfb=False))
    assert not r.ran and r.message.startswith("skipped: needs xvfb-run and xwininfo")
    assert runner.gui_argv is None


def test_status_needs_deep_for_gui_and_verify_takes_it(home, tmp_path):
    from test_cli import platform_of

    fs, run = machine()
    runner = GuiRunner(run)
    host = cli.Host(fs, runner, {"HOME": "/home/esim", "ESIMTM_HOME": str(tmp_path / "log"),
                                 "PATH": "/usr/local/bin:/usr/bin:/bin"},
                    platform_of("full-24.04"), width=100)  # fmt: skip
    assert cli.main(["status", "--gui"], host, io.StringIO()) == cli.EXIT_USAGE
    out = io.StringIO()
    cli.main(["--json", "verify", "--profile", "analog", "--gui"], host, out)
    checks = {c["check"]: c for c in json.loads(out.getvalue())["checks"]}
    assert checks["kicad-gui"]["ok"] is True
