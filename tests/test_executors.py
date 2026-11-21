"""Executors with FakeRunner: the exact argv, update-once, lock and failure messages,
config edits with backup and rollback, eSim's installer with its prerequisites."""

import os
import sys

import pytest

from esimtm.executors import ExecError
from esimtm.executors.apt import Apt
from esimtm.executors.config_edit import ConfigEditor, atomic_write, set_ini_key
from esimtm.executors.delegate import Delegate, free_bytes
from esimtm.hostfs import FakeFS
from esimtm.planner import (
    APT_UPDATE,
    DELEGATE_SCRIPT,
    Action,
    ConfigEdit,
    Kind,
    apt_install,
    apt_purge,
)
from esimtm.runner import FakeRunner, Result, Runner

OK = 0


def fake(*pairs):
    run = FakeRunner()
    for argv, rc, out in pairs:
        run.add(Result(tuple(argv), rc, out, ""))
    return run


# ------------------------------------------------------------------- apt
def test_apt_argv_is_noninteractive_through_sudo_and_waits_for_the_lock():
    argv = apt_install(("make",))
    assert argv[:4] == ("sudo", "env", "DEBIAN_FRONTEND=noninteractive", "NEEDRESTART_MODE=l")
    assert ("-o", "DPkg::Lock::Timeout=120") == argv[5:7]
    assert argv[-3:] == ("-y", "--no-install-recommends", "make")


def test_update_runs_once_before_the_first_install():
    run = fake((APT_UPDATE, OK, ""), (apt_install(("make",)), OK, ""),
               (apt_install(("gcc",)), OK, ""))  # fmt: skip
    apt = Apt(run)
    apt.execute(Action(Kind.INSTALL, ("make",), "apt", "r", commands=(apt_install(("make",)),)))
    apt.install(("gcc",))
    assert run.calls == [APT_UPDATE, apt_install(("make",)), apt_install(("gcc",))]


def test_purge_only_needs_no_update_and_a_ppa_refreshes_lists():
    helper = apt_install(("software-properties-common",))
    ppa = ("sudo", "add-apt-repository", "-y", "ppa:kicad/kicad-9.0-releases")
    kicad = apt_install(("kicad",))
    run = fake((apt_purge(("ghdl-mcode",)), OK, ""), (APT_UPDATE, OK, ""), (helper, OK, ""),
               (ppa, OK, ""), (kicad, OK, ""))  # fmt: skip
    apt = Apt(run)
    apt.execute(Action(Kind.SWITCH_VARIANT, ("ghdl",), "apt", "r",
                       commands=(apt_purge(("ghdl-mcode",)),)))  # fmt: skip
    assert run.calls == [apt_purge(("ghdl-mcode",))]
    apt.execute(Action(Kind.INSTALL, ("kicad",), "apt", "r", commands=(helper, ppa, kicad)))
    assert run.calls[1:] == [APT_UPDATE, helper, ppa, APT_UPDATE, kicad]


def test_lock_held_failure_is_explained():
    run = fake((APT_UPDATE, 100, "E: Could not get lock /var/lib/dpkg/lock-frontend. It is held"))
    with pytest.raises(ExecError, match="still held the package lock after 120 s") as exc:
        Apt(run).update()
    assert exc.value.command == APT_UPDATE and "apt-get" in exc.value.command_line


def test_other_failures_name_the_last_line_and_timeouts():
    run = fake((APT_UPDATE, 100, "Reading...\nE: Unable to locate package nope\n"))
    with pytest.raises(ExecError, match="exit code 100: E: Unable to locate package nope"):
        Apt(run).update()
    run = FakeRunner({APT_UPDATE: Result(APT_UPDATE, 124, "", "", True)})
    with pytest.raises(ExecError, match="timed out"):
        Apt(run).update()


def test_emit_receives_every_line():
    seen = []
    run = fake((APT_UPDATE, OK, "Hit:1 a\nHit:2 b\n"))
    Apt(run, seen.append).update()
    assert seen == ["Hit:1 a", "Hit:2 b"]


# ---------------------------------------------------------------- config
def test_set_ini_key():
    text = "[NGHDL]\nDIGITAL_MODEL = %(NGHDL_HOME)s/src\n# keep me\n[COSIM]\nVVP = /v\n"
    out = set_ini_key(text, "NGHDL", "NGHDL_HOME", "/h/nghdl-simulator")
    assert out.splitlines()[:3] == ["[NGHDL]", "NGHDL_HOME = /h/nghdl-simulator",
                                    "DIGITAL_MODEL = %(NGHDL_HOME)s/src"]  # fmt: skip
    assert "# keep me" in out and "VVP = /v" in out
    again = set_ini_key(out, "NGHDL", "NGHDL_HOME", "/other")
    assert again.count("NGHDL_HOME =") == 1 and "NGHDL_HOME = /other" in again
    assert set_ini_key("", "NGHDL", "K", "v") == "[NGHDL]\nK = v\n"
    assert set_ini_key("[A]\nx = 1\n", "B", "K", "v") == "[A]\nx = 1\n\n[B]\nK = v\n"
    assert set_ini_key("[NGHDL]\nk: old\n", "NGHDL", "K", "v") == "[NGHDL]\nK = v\n"


def test_config_edit_backs_up_and_rolls_back(tmp_path):
    cfg = tmp_path / "home" / ".nghdl" / "config.ini"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("[NGHDL]\nRELEASE = x\n")
    cfg.chmod(0o640)
    editor = ConfigEditor(tmp_path / "backups", clock=lambda: "T1")
    backup = editor.apply(ConfigEdit(str(cfg), "NGHDL", "NGHDL_HOME", "/b"))
    assert backup == tmp_path / "backups" / "config.ini.T1"
    assert backup.read_text() == "[NGHDL]\nRELEASE = x\n"
    assert cfg.read_text() == "[NGHDL]\nNGHDL_HOME = /b\nRELEASE = x\n"
    assert cfg.stat().st_mode & 0o777 == 0o640  # permissions kept
    new = tmp_path / "home" / "new.ini"
    assert editor.apply(ConfigEdit(str(new), "S", "K", "v")) is None
    assert editor.rollback() == [new, cfg]
    assert not new.exists() and cfg.read_text() == "[NGHDL]\nRELEASE = x\n"
    assert editor.rollback() == []


def test_config_edit_failure_is_an_exec_error(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(ExecError, match="cannot edit"):
        ConfigEditor(tmp_path / "b").apply(ConfigEdit(str(blocker / "c.ini"), "S", "K", "v"))


def test_atomic_write_leaves_no_temp_file_on_error(tmp_path, monkeypatch):
    target = tmp_path / "c.ini"
    target.write_text("old")

    def boom(*a):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        atomic_write(target, "new")
    assert target.read_text() == "old" and sorted(p.name for p in tmp_path.iterdir()) == ["c.ini"]


# -------------------------------------------------------------- delegate
TREE = "/home/esim/eSim"
ENV = {"HOME": "/home/esim", "PATH": "/usr/bin"}
DELEGATE = Action(Kind.INSTALL, ("iverilog", "ngspice-nghdl"), "delegate", "r",
                  commands=(DELEGATE_SCRIPT,), cwd=f"{TREE}/nghdl")  # fmt: skip


def delegate(run, tmp_path, tools=("make", "gcc"), free=5e9, seen=None):
    fs = FakeFS({f"/usr/bin/{t}": None for t in tools})
    sink = seen if seen is not None else []
    return Delegate(run, fs, ENV, tmp_path, sink.append, lambda p: int(free),
                    clock=lambda: "T")  # fmt: skip


def test_delegate_runs_esims_installer_and_logs_its_output(tmp_path):
    seen = []
    run = fake((DELEGATE_SCRIPT, OK, ">>> Preflight checks\n>>> NGHDL installed successfully\n"))
    d = delegate(run, tmp_path, seen=seen)
    d.execute(DELEGATE)
    assert run.calls == [DELEGATE_SCRIPT]
    log = (tmp_path / "T-install-nghdl.log").read_text()
    assert log.startswith(f"$ (in {TREE}/nghdl) ./install-nghdl.sh --install\n")
    assert ">>> NGHDL installed successfully" in log and seen[-1].endswith("successfully")


def test_delegate_prerequisites(tmp_path):
    run = FakeRunner()
    with pytest.raises(ExecError, match="needs make on PATH"):
        delegate(run, tmp_path, tools=("gcc",)).execute(DELEGATE)
    with pytest.raises(ExecError, match="only 1.5 GB free"):
        delegate(run, tmp_path, free=1.5e9).execute(DELEGATE)
    assert run.calls == []  # nothing ran


def test_delegate_failure_points_at_the_log(tmp_path):
    run = fake((DELEGATE_SCRIPT, 1, "building...\nERROR: less than 2 GB free\n"))
    with pytest.raises(ExecError, match="failed \\(exit 1\\): ERROR: less than 2 GB free"):
        delegate(run, tmp_path).execute(DELEGATE)


def test_free_bytes_on_this_machine(tmp_path):
    assert free_bytes(str(tmp_path)) > 0


# ----------------------------------------------------------- Runner.stream
def test_real_stream_passes_lines_and_handles_errors(tmp_path):
    seen = []
    code = "import sys; print('a'); print('b', file=sys.stderr)"
    res = Runner().stream([sys.executable, "-c", code], seen.append, timeout=20, cwd=tmp_path)
    assert res.ok and sorted(seen) == ["a", "b"] and "a\n" in res.stdout
    slow = Runner().stream([sys.executable, "-c", "import time; time.sleep(5)"], seen.append,
                           timeout=0.5)  # fmt: skip
    assert slow.timed_out and slow.rc == 124
    assert Runner().stream(["/nonexistent-esimtm"], seen.append).rc == 127
    assert Runner().stream([str(tmp_path)], seen.append).rc == 126
    with pytest.raises(ValueError):
        Runner().stream([], seen.append)
