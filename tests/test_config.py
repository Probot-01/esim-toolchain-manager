"""esimtm config: show, apply, snapshot and rollback (T8.1, T8.2).

The tools come from the real captures (tests/corpus.py, tests/machines.py);
the two config files are real files in tmp_path, mounted into the described
machine with an OverlayFS, so the writes, the atomic replace and the
byte-identical restore are tested on a real disk.
"""

import io
import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import machines
import pytest
from corpus import ENV, HOME, world
from test_cli import platform_of

from esimtm import cli, config
from esimtm.executors.config_edit import atomic_write_bytes
from esimtm.hostfs import OverlayFS
from esimtm.log import ActionLog

NGHDL_CFG = f"{HOME}/.nghdl/config.ini"
ESIM_CFG = f"{HOME}/.esim/config.ini"


class Machine:
    """A described machine whose two config files live in ``tmp``."""

    def __init__(self, fs, run, tmp: Path, image="full-24.04", **host_kw):
        self.tmp = tmp
        self.real = {ESIM_CFG: tmp / "esim" / "config.ini", NGHDL_CFG: tmp / "nghdl" / "config.ini"}
        for virtual, real in self.real.items():
            real.parent.mkdir(parents=True, exist_ok=True)
            text = fs.read_text(virtual)
            if text is not None:
                real.write_bytes(text.encode("utf-8"))
        self.fs = OverlayFS(fs, {v: str(r) for v, r in self.real.items()})
        env = {**ENV, "ESIMTM_HOME": str(tmp / "tm")}
        host_kw.setdefault("width", 100)
        self.host = cli.Host(self.fs, run, env, platform_of(image), **host_kw)

    def nghdl(self) -> bytes:
        return self.real[NGHDL_CFG].read_bytes()

    def esim(self) -> bytes:
        return self.real[ESIM_CFG].read_bytes()

    def cli(self, *argv, ask=None):
        out = io.StringIO()
        if ask is None:
            code = cli.main(list(argv), self.host, out)
        else:
            saved = config.run

            def patched(*a, **k):
                return saved(*a, ask=ask, **k)

            config.run = patched
            try:
                code = cli.main(list(argv), self.host, out)
            finally:
                config.run = saved
        return code, out.getvalue()

    def json(self, *argv):
        code, text = self.cli("--json", *argv)
        return code, json.loads(text)

    @property
    def snapshots(self) -> Path:
        return self.tmp / "tm" / "snapshots"


@pytest.fixture
def healthy(tmp_path):
    return Machine(*world("full-24.04"), tmp_path)


@pytest.fixture
def f8(tmp_path):
    return Machine(*machines.f8(), tmp_path)


@pytest.fixture
def f5(tmp_path):
    return Machine(*machines.f5(), tmp_path)


# ------------------------------------------------------------------ show
def test_show_on_a_healthy_machine_lists_keys_and_paths(healthy):
    code, text = healthy.cli("config", "show")
    assert code == 0, text
    assert "~/.esim/config.ini" in text and "~/.nghdl/config.ini" in text
    assert "eSim_HOME = /home/esim/eSim" in text
    assert "DIGITAL_MODEL = %(NGHDL_HOME)s/src/xspice/icm  ->  /home/esim/nghdl-simulator" in text
    assert "ngspice-nghdl" in text and "(nghdl:NGHDL_HOME)" in text
    assert "has libvvp" in text
    assert "problem:" not in text  # notes only: the capture holds only part of the eSim tree


def test_show_json(healthy):
    code, doc = healthy.json("config", "show")
    assert code == 0 and doc["exit_code"] == 0 and doc["command"] == "config show"
    names = [f["name"] for f in doc["files"]]
    assert names == ["esim", "nghdl"]
    nghdl = doc["files"][1]
    home = next(e for e in nghdl["entries"] if e["key"] == "NGHDL_HOME")
    assert home["value"] == f"{HOME}/nghdl-simulator"
    tools = {r["tool"]: r for r in doc["effective"]}
    assert tools["iverilog"]["libvvp"] is True
    assert [f for f in doc["findings"] if f["level"] == "problem"] == []


def test_show_reports_f8_and_names_the_fix(f8):
    code, doc = f8.json("config", "show")
    assert code == 1
    (finding,) = [f for f in doc["findings"] if f["level"] == "problem"]
    assert finding["code"] == "NGHDL_HOME_MISSING" and finding["fix"] == "esimtm config apply"


def test_show_reports_f5(f5):
    code, doc = f5.json("config", "show")
    assert code == 1
    assert [f["code"] for f in doc["findings"] if f["level"] == "problem"] == ["COSIM_NO_LIBVVP"]


def test_show_reports_an_unparseable_file(healthy):
    healthy.real[NGHDL_CFG].write_text("NGHDL_HOME = /x\n[NGHDL]\n")
    code, doc = healthy.json("config", "show")
    assert code == 1
    assert doc["files"][1]["parse_error"].startswith("File contains no section headers")
    assert any(f["code"] == "UNPARSEABLE" for f in doc["findings"])


def test_show_reports_a_root_owned_file_with_the_chown(healthy, monkeypatch):
    monkeypatch.setattr(config, "_euid", lambda: os.getuid() + 1)
    code, text = healthy.cli("config", "show")
    assert code == 1
    assert "not to you" in text and 'sudo chown -R "$USER": ~/.nghdl' in text


def test_show_reports_a_stale_esim_home(tmp_path):
    fs, run = world("full-24.04")
    fs.add(ESIM_CFG, fs.read_text(ESIM_CFG).replace("/home/esim/eSim", "/home/esim/eSim-2.5"))
    m = Machine(fs, run, tmp_path)
    code, doc = m.json("config", "show")
    stale = next(f for f in doc["findings"] if f["code"] == "ESIM_HOME_STALE")
    assert stale["level"] == "note" and code == 0  # F9: breaks no flow
    assert stale["fix"] == "esimtm config apply --set eSim.eSim_HOME=/home/esim/eSim"


# ------------------------------------------------------------------ apply
def test_apply_repairs_f8_with_a_snapshot_and_keeps_the_rest(f8):
    original = f8.nghdl()
    code, text = f8.cli("config", "apply", "--yes")
    assert code == 0, text
    after = f8.nghdl().decode()
    assert f"NGHDL_HOME = {HOME}/nghdl-simulator" in after
    # every other line survives, interpolations included
    for line in original.decode().splitlines():
        assert line in after.splitlines()
    # eSim now runs its build; apt's ngspice still shadows it on PATH (install purges that)
    assert "ngspice-nghdl: WRONG_VARIANT -> SHADOWED" in text
    (snap,) = config.list_snapshots(f8.snapshots)
    assert snap.stored("nghdl").read_bytes() == original
    assert f"esimtm config rollback {snap.id}" in text


def test_apply_repairs_f5_cosim(f5):
    code, doc = f5.json("config", "apply", "--yes")
    assert code == 0, doc
    keys = {c["key"]: c["new"] for c in doc["changes"]}
    prefix = f"{HOME}/nghdl-simulator/iverilog"
    assert keys == {
        "IVERILOG": f"{prefix}/bin/iverilog",
        "VVP": f"{prefix}/bin/vvp",
        "IVERILOG_LIB": f"{prefix}/lib",
    }
    assert doc["state_changes"] == {"iverilog": ["WRONG_VARIANT", "OK"]}


def test_apply_on_a_healthy_machine_changes_nothing(healthy):
    before = healthy.nghdl()
    code, text = healthy.cli("config", "apply", "--yes")
    assert code == 0 and "Nothing to change." in text
    assert healthy.nghdl() == before and not healthy.snapshots.exists()


def test_dry_run_writes_nothing(f8):
    before = f8.nghdl()
    code, text = f8.cli("config", "apply", "--dry-run")
    assert code == 0 and "NGHDL_HOME = /home/esim/nghdl-simulator (new key)" in text
    assert f8.nghdl() == before and not f8.snapshots.exists()


def test_set_changes_a_known_key_and_validates_it(healthy):
    code, _ = healthy.cli("config", "apply", "--yes", "--set", "COSIM.VVP=/nowhere/vvp")
    assert code == 2
    code, _ = healthy.cli("config", "apply", "--yes", "--set", "COSIM.TYPO=/usr/bin/vvp")
    assert code == 2
    code, _ = healthy.cli("config", "apply", "--yes", "--set", "eSim.eSim_HOME=/home/esim/eSim")
    assert code == 0  # same value: nothing to change


def test_set_esim_home_repairs_f9(tmp_path):
    fs, run = world("full-24.04")
    fs.add(ESIM_CFG, fs.read_text(ESIM_CFG).replace("/home/esim/eSim", "/home/esim/gone"))
    m = Machine(fs, run, tmp_path)
    code, _ = m.cli("config", "apply", "--yes", "--set", "esim.esim_home=/home/esim/eSim")
    assert code == 0
    assert "eSim_HOME = /home/esim/eSim\n" in m.esim().decode()
    assert "LICENSE = %(eSim_HOME)s/LICENSE" in m.esim().decode()


def test_apply_refuses_root_owned_files_and_prints_the_chown(f8, monkeypatch, capsys):
    monkeypatch.setattr(config, "_euid", lambda: os.getuid() + 1)
    before = f8.nghdl()
    code, _ = f8.cli("config", "apply", "--yes")
    assert code == 4
    assert 'sudo chown -R "$USER": ~/.nghdl' in capsys.readouterr().err
    assert f8.nghdl() == before and not f8.snapshots.exists()


def test_apply_refuses_as_root_and_without_a_terminal(f8):
    from dataclasses import replace

    root = Machine.__new__(Machine)
    root.__dict__.update(f8.__dict__)
    root.host = replace(f8.host, platform=replace(f8.host.platform, root=True))
    assert root.cli("config", "apply", "--yes")[0] == 4
    assert f8.cli("config", "apply")[0] == 4  # no tty, no --yes


def test_declining_the_prompt_changes_nothing(tmp_path):
    m = Machine(*machines.f8(), tmp_path, tty=True)
    before = m.nghdl()
    code, text = m.cli("config", "apply", ask=lambda q: "n")
    assert code == 4 and "Cancelled" in text and m.nghdl() == before


def test_a_change_that_makes_a_tool_worse_is_undone(f8, monkeypatch):
    original = f8.nghdl()
    real_plan = config.plan_changes

    def bad_plan(*a, **k):  # also point [COSIM] IVERILOG at nothing: eSim finds no iverilog
        return [
            *real_plan(*a, **k),
            config.Change("nghdl", "COSIM", "IVERILOG", None, "/nowhere/iverilog", "test"),
        ]

    monkeypatch.setattr(config, "plan_changes", bad_plan)
    code, text = f8.cli("config", "apply", "--yes")
    assert code == 3 and "was restored" in text and "iverilog" in text
    assert f8.nghdl() == original


def test_a_failed_write_is_undone(f8, monkeypatch):
    original = f8.nghdl()

    def failing(path, data, mode=None):
        raise OSError("disk full")

    monkeypatch.setattr(config, "atomic_write_bytes", failing)
    code, text = f8.cli("config", "apply", "--yes")
    assert code == 3 and "disk full" in text
    assert f8.nghdl() == original


def test_apply_is_logged(f8):
    f8.cli("config", "apply", "--yes")
    (record,) = ActionLog(f8.tmp / "tm").read()
    assert record["command"] == "config apply" and record["exit_code"] == 0
    assert record["snapshot"] and record["changes"][0].startswith("[NGHDL] NGHDL_HOME")


# ------------------------------------------------------------------ rollback
def test_write_then_rollback_restores_byte_identical_files(f8):
    # odd bytes on purpose: CRLF, a trailing space, no final newline, a comment, UTF-8
    weird = b"; \xc3\xa9Sim config\r\n[NGHDL]\r\nDIGITAL_MODEL = %(NGHDL_HOME)s/src/xspice/icm \r\n"
    weird += b"[SRC]\r\nSRC_HOME = /home/esim/eSim/nghdl"
    f8.real[NGHDL_CFG].write_bytes(weird)
    os.chmod(f8.real[NGHDL_CFG], 0o640)
    esim_before = f8.esim()
    assert f8.cli("config", "apply", "--yes")[0] == 0
    assert f8.nghdl() != weird
    code, doc = f8.json("config", "rollback", "--yes")
    assert code == 0, doc
    assert f8.nghdl() == weird and f8.esim() == esim_before
    assert stat.S_IMODE(f8.real[NGHDL_CFG].stat().st_mode) == 0o640
    assert all(f["identical"] for f in doc["files"])
    # the rollback saved the repaired files first, so it can be undone too
    assert f8.cli("config", "rollback", doc["saved"], "--yes")[0] == 0
    assert "NGHDL_HOME = /home/esim/nghdl-simulator" in f8.nghdl().decode()


def test_rollback_removes_a_file_that_did_not_exist(tmp_path):
    fs, run = machines.f8()
    del fs.files[NGHDL_CFG]
    m = Machine(fs, run, tmp_path)
    assert not m.real[NGHDL_CFG].exists()
    assert m.cli("config", "apply", "--yes")[0] == 0
    assert m.real[NGHDL_CFG].exists()
    assert m.cli("config", "rollback", "--yes")[0] == 0
    assert not m.real[NGHDL_CFG].exists()


def test_rollback_list_unknown_id_and_none(f8):
    code, text = f8.cli("config", "rollback", "--list")
    assert code == 0 and "No snapshots" in text
    assert f8.cli("config", "rollback", "--yes")[0] == 1
    f8.cli("config", "apply", "--yes")
    code, doc = f8.json("config", "rollback", "--list")
    assert code == 0 and len(doc["snapshots"]) == 1
    assert doc["snapshots"][0]["reason"] == "before config apply"
    assert f8.cli("config", "rollback", "19990101T000000Z", "--yes")[0] == 2


def test_a_damaged_snapshot_is_not_restored(f8):
    f8.cli("config", "apply", "--yes")
    (snap,) = config.list_snapshots(f8.snapshots)
    snap.stored("nghdl").write_bytes(b"tampered")
    now = f8.nghdl()
    assert f8.cli("config", "rollback", "--yes")[0] == 1
    assert f8.nghdl() == now


def test_only_the_newest_ten_snapshots_are_kept(healthy):
    files = config.read_configs(healthy.fs, HOME)
    stamps = iter(f"20261121T2300{i:02d}Z" for i in range(13))
    for _ in range(13):
        config.save_snapshot(healthy.fs, files, healthy.snapshots, "t", clock=lambda: next(stamps))
    ids = [s.id for s in config.list_snapshots(healthy.snapshots)]
    assert ids == [f"20261121T2300{i:02d}Z" for i in range(3, 13)]


def test_snapshot_ids_never_collide(healthy):
    files = config.read_configs(healthy.fs, HOME)
    ids = [
        config.save_snapshot(
            healthy.fs, files, healthy.snapshots, "t", clock=lambda: "20261121T230000Z"
        ).id
        for _ in range(3)
    ]
    assert ids == ["20261121T230000Z", "20261121T230000Z-2", "20261121T230000Z-3"]
    listed = [s.id for s in config.list_snapshots(healthy.snapshots)]
    assert listed == ids
    assert not [p for p in healthy.snapshots.iterdir() if p.name.startswith(".")]


# ---------------------------------------------------------------- crash safety
CRASH = textwrap.dedent(
    """
    import os, sys
    from pathlib import Path
    from esimtm.executors import config_edit
    def die(src, dst):
        os._exit(9)  # a real crash: no cleanup, no exception handlers
    config_edit.os.replace = die
    config_edit.atomic_write_bytes(Path(sys.argv[1]), b"[NGHDL]\\nNGHDL_HOME = /new\\n" * 50000)
    """
)


def test_a_crash_mid_write_leaves_the_old_file_intact(tmp_path):
    target = tmp_path / "config.ini"
    target.write_bytes(b"[NGHDL]\nNGHDL_HOME = /old\n")
    src = Path(config.__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, "-c", CRASH, str(target)], env={**os.environ, "PYTHONPATH": str(src)}
    )
    assert proc.returncode == 9
    assert target.read_bytes() == b"[NGHDL]\nNGHDL_HOME = /old\n"
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "config.ini"]
    assert len(leftovers) == 1 and leftovers[0].startswith(".config.ini.")  # the unused temp file


def test_atomic_write_keeps_the_mode_and_gives_new_files_the_umask_mode(tmp_path):
    old = tmp_path / "a.ini"
    old.write_text("x")
    os.chmod(old, 0o600)
    atomic_write_bytes(old, b"y")
    assert stat.S_IMODE(old.stat().st_mode) == 0o600
    new = tmp_path / "b.ini"
    mask = os.umask(0o022)
    try:
        atomic_write_bytes(new, b"z")
    finally:
        os.umask(mask)
    assert stat.S_IMODE(new.stat().st_mode) == 0o644


def test_a_described_machine_is_never_written(tmp_path, capsys):
    fs, run = machines.f8()
    host = cli.Host(fs, run, {**ENV, "ESIMTM_HOME": str(tmp_path)}, platform_of("full-24.04"))
    code = cli.main(["config", "apply", "--yes"], host, io.StringIO())
    assert code == 4 and "only described" in capsys.readouterr().err


def test_config_needs_an_action(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["config"])
    assert exc.value.code == 2


# ------------------------------------------- config problems in status (eval H4)
def _edit_nghdl(m, old: str, new: str) -> None:
    text = m.nghdl().decode()
    assert old in text
    m.real[NGHDL_CFG].write_text(text.replace(old, new, 1))


def test_status_reports_a_key_nghdl_reads_without_fallback(healthy):
    # eSim's NGHDL and NgVeri stop with NoOptionError (model_generation.py:48-51)
    _edit_nghdl(healthy, "SRC_HOME = /home/esim/eSim/nghdl\n", "")
    code, doc = healthy.json("status")
    assert code == 1
    assert {p["code"] for p in doc["config_problems"]} >= {"KEY_MISSING"}
    flows = {f["flow"]: f for f in doc["flows"]}
    assert not flows["nghdl"]["ready"] and not flows["ngveri"]["ready"]
    assert "config: [SRC] SRC_HOME is not set" in flows["nghdl"]["reason"]
    assert flows["simulation"]["ready"] and flows["dcosim"]["ready"]  # they do not read [SRC]
    code, text = healthy.cli("status")
    assert "eSim's config files: " in text and "eSim flows" in text


def test_status_reports_a_build_directory_that_does_not_exist(healthy):
    _edit_nghdl(healthy, "RELEASE = %(NGHDL_HOME)s/release", "RELEASE = /nonexistent/release")
    code, doc = healthy.json("status")
    assert code == 1 and [p["code"] for p in doc["config_problems"]] == ["PATH_MISSING"]
    assert "/nonexistent/release is not a directory" in doc["config_problems"][0]["message"]


def test_a_missing_license_file_is_not_a_problem(healthy):
    # eSim only prints LICENSE, and a missing file is non-fatal (ngspice_ghdl.py:90-95)
    _edit_nghdl(healthy, "LICENSE = %(SRC_HOME)s/LICENSE", "LICENSE = /nonexistent/LICENSE")
    code, doc = healthy.json("status")
    assert code == 0 and doc["config_problems"] == []


def test_apply_restores_the_src_section_as_install_nghdl_writes_it(healthy):
    text = healthy.nghdl().decode()
    start, end = text.index("[SRC]"), text.index("[COSIM]")
    healthy.real[NGHDL_CFG].write_text(text[:start] + text[end:])
    assert healthy.cli("status")[0] == 1
    code, out = healthy.cli("config", "apply", "--yes")
    assert code == 0, out
    after = healthy.nghdl().decode()
    assert "SRC_HOME = /home/esim/eSim/nghdl" in after
    assert "LICENSE = %(SRC_HOME)s/LICENSE" in after
    code, doc = healthy.json("status")
    assert code == 0 and doc["config_problems"] == []


def test_no_esim_config_blocks_ngveri_and_apply_writes_it_as_install_esim_does(tmp_path):
    # eSim's maker sets Appconfig.lib_loc only from [eSim] eSim_HOME (Appconfig.py:26-28);
    # without it NgVeri's KiCad symbol step stops (createkicad.py:46)
    fs, run = world("full-24.04")
    del fs.files[ESIM_CFG]
    m = Machine(fs, run, tmp_path)
    assert not m.real[ESIM_CFG].exists()
    code, doc = m.json("status")
    assert code == 1
    assert [(p["file"], p["code"]) for p in doc["config_problems"]] == [("esim", "MISSING")]
    flows = {f["flow"]: f for f in doc["flows"]}
    assert not flows["ngveri"]["ready"] and flows["nghdl"]["ready"]
    code, out = m.cli("config", "apply", "--yes")
    assert code == 0, out
    written = m.esim().decode()
    assert "eSim_HOME = /home/esim/eSim" in written
    assert "KicadLib = %(eSim_HOME)s/library/kicadLibrary" in written
    code, doc = m.json("status")
    assert code == 0 and doc["config_problems"] == []


def test_a_downloaded_tree_without_launcher_is_found_through_src_home(tmp_path):
    # esimtm install next to a downloaded eSim: no /usr/bin/esim, no ~/.esim/config.ini,
    # but install-nghdl.sh recorded [SRC] SRC_HOME = <tree>/nghdl (IN:84, IN:441)
    fs, run = world("full-24.04")
    del fs.files[ESIM_CFG]
    del fs.files["/usr/bin/esim"]
    m = Machine(fs, run, tmp_path)
    code, out = m.cli("config", "apply", "--yes")
    assert code == 0, out
    assert "eSim_HOME = /home/esim/eSim" in m.esim().decode()


@pytest.mark.with_checks
def test_install_writes_the_esim_config_itself_with_a_snapshot(tmp_path):
    # the same changes as `config apply`, shown in the plan first, no separate step
    from check_fakes import CheckRunner

    fs, run = world("full-24.04")
    del fs.files[ESIM_CFG]
    m = Machine(fs, CheckRunner(run), tmp_path, tty=True, clock=lambda: 0.0)
    code, out = m.cli("plan", "--profile", "full")
    assert "Then write ~/.esim/config.ini" in out and "eSim_HOME = /home/esim/eSim" in out
    code, out = m.cli("install", "--profile", "full", "--yes")
    assert "Wrote ~/.esim/config.ini (snapshot" in out, out
    written = m.esim().decode()
    assert "eSim_HOME = /home/esim/eSim" in written
    assert "MODELICA_MAP_JSON = %(eSim_HOME)s/library/ngspicetoModelica/Mapping.json" in written
    assert len(list(m.snapshots.iterdir())) == 1  # rollback-able like config apply
    code, doc = m.json("status")
    assert doc["config_problems"] == []
    assert "install wrote ~/.esim/config.ini" in m.cli("log", "--tail", "5")[1]
    # and a second install has nothing left to write
    code, out = m.cli("install", "--profile", "full", "--yes")
    assert "Wrote ~/.esim/config.ini" not in out and "Nothing to install." in out
