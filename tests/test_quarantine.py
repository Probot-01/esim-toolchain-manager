"""quarantine: install --quarantine-unowned moves an unowned shadowing file aside,
`quarantine restore` puts it back byte-identical; every refusal leaves the file alone.

The planning tests use the composed F2 and F6 machines (tests/machines.py). The
move and restore tests use real files under tmp_path, with dpkg answered by a
fake runner.
"""

import io
import json
import os
import stat
from types import SimpleNamespace

import machines
import pytest
from test_planner import M, host, plan_for

from esimtm import cli, installer, planner, quarantine
from esimtm.planner import Kind
from esimtm.runner import FakeRunner, Result


def snap_of(name, tmp_path):
    fs, run = machines.FAULTS[name]()
    h = host(fs, run, tmp_path, "full-24.04")
    return h, cli.take_snapshot(M, h, with_doctor=False)


# ------------------------------------------------------------------ candidates and plans
@pytest.mark.parametrize("case, tool, path, behind", [
    ("F2", "ghdl", "/usr/local/bin/ghdl", "/usr/bin/ghdl"),
    ("F6", "verilator", "/usr/local/bin/verilator", "/usr/bin/verilator"),
])  # fmt: skip
def test_the_unowned_shadowing_file_is_the_one_candidate(case, tool, path, behind, tmp_path):
    _, snap = snap_of(case, tmp_path)
    (c,) = quarantine.candidates(snap)
    assert (c.tool, c.path, c.shadows) == (tool, path, behind)
    assert c.package and "belongs to no package" in c.why


@pytest.mark.parametrize("case", ["F1", "F3", "F4", "F5", "F8", "F11", "F12", "F13", "F15"])
def test_no_other_fault_has_a_candidate(case, tmp_path):
    # owned culprits, config-named binaries and missing tools are never candidates
    _, snap = snap_of(case, tmp_path)
    assert quarantine.candidates(snap) == []


def test_a_healthy_machine_has_no_candidate(tmp_path):
    from corpus import world

    fs, run = world("full-24.04")
    h = host(fs, run, tmp_path, "full-24.04")
    assert quarantine.candidates(cli.take_snapshot(M, h, with_doctor=False)) == []


def test_nothing_packaged_behind_it_is_not_a_candidate(tmp_path):
    # moving the only ghdl would leave none: suggest only
    fs, run = machines.FAULTS["F2"]()
    del fs.files["/usr/bin/ghdl"]
    h = host(fs, run, tmp_path, "full-24.04")
    assert quarantine.candidates(cli.take_snapshot(M, h, with_doctor=False)) == []


def test_without_the_flag_the_plan_only_suggests(tmp_path):
    plan = plan_for(*machines.FAULTS["F2"](), tmp_path, "full", "full-24.04")
    assert plan.actions == () and plan.held[0].kind is Kind.MANUAL


@pytest.mark.parametrize("writable", [True, False])
def test_with_the_flag_the_manual_step_becomes_a_quarantine_action(writable, tmp_path, monkeypatch):
    monkeypatch.setattr(installer.os, "access", lambda p, m: writable)
    h, snap = snap_of("F2", tmp_path)
    plan = installer.build_plan(M, h, snap, "full", None, quarantine_unowned=True)
    (a,) = plan.actions
    assert plan.held == ()
    assert a.kind is Kind.QUARANTINE and a.backend == "quarantine"
    assert a.quarantine == "/usr/local/bin/ghdl" and a.tools == ("ghdl",)
    assert a.needs_sudo is not writable and not a.needs_network
    assert a.commands[0][-3:-1] == ("--", "/usr/local/bin/ghdl")
    assert (a.commands[0][0] == "sudo") is not writable
    assert planner.plan_json(plan)["actions"][0]["quarantine"] == "/usr/local/bin/ghdl"


def test_the_flag_changes_nothing_when_there_is_no_candidate(tmp_path):
    fs, run = machines.FAULTS["F3"]()
    h = host(fs, run, tmp_path, "full-24.04")
    snap = cli.take_snapshot(M, h, with_doctor=False)
    assert (installer.build_plan(M, h, snap, "full", None, quarantine_unowned=True)
            == installer.build_plan(M, h, snap, "full", None))  # fmt: skip


def test_plan_shows_the_move_and_its_restore_command(tmp_path, monkeypatch):
    monkeypatch.setattr(installer.os, "access", lambda p, m: False)
    fs, run = machines.FAULTS["F6"]()
    out = io.StringIO()
    code = cli.main(["plan", "--profile", "full", "--quarantine-unowned"],
                    host(fs, run, tmp_path, "full-24.04"), out)  # fmt: skip
    text = out.getvalue()
    assert code == 0
    assert "quarantine" in text and "/usr/local/bin/verilator" in text
    assert "sudo mv -- /usr/local/bin/verilator" in text


# ------------------------------------------------------------------ move and restore
def real_host(tmp_path, runner):
    env = {"HOME": str(tmp_path / "home"), "ESIMTM_HOME": str(tmp_path / "log")}
    return SimpleNamespace(env=env, runner=runner, tty=False)


def unowned(*paths):
    run = FakeRunner()
    for p in paths:
        run.add(Result(("dpkg", "-S", p), 1, "", f"dpkg-query: no path found matching {p}\n"))
    return run


def make_file(tmp_path, data=b"\x7fELF fake ghdl\r\nno final newline", mode=0o751):
    d = tmp_path / "usr-local-bin"
    d.mkdir(exist_ok=True)
    f = d / "ghdl"
    f.write_bytes(data)
    f.chmod(mode)
    return str(f)


def cand(path):
    return quarantine.Candidate("ghdl", path, "/usr/bin/ghdl", "ghdl", "mcode shadows gcc")


def test_move_then_restore_is_byte_identical_with_mode(tmp_path):
    path = make_file(tmp_path)
    before = (open(path, "rb").read(), stat.S_IMODE(os.stat(path).st_mode))
    h = real_host(tmp_path, unowned(path))
    lines = []
    qdir = quarantine.move(h, cand(path), lines.append)
    assert not os.path.lexists(path)
    info = json.loads((qdir / "quarantine.json").read_text())
    assert info["path"] == path and info["mode"] == 0o751 and info["symlink"] is False
    assert "restore: esimtm quarantine restore" in lines[0]
    (entry,) = quarantine.entries(h.env)
    quarantine.restore(h, entry, lines.append)
    assert (open(path, "rb").read(), stat.S_IMODE(os.stat(path).st_mode)) == before
    assert quarantine.entries(h.env) == [] and not qdir.exists()
    log = [json.loads(ln) for ln in (tmp_path / "log" / "actions.jsonl").read_text().splitlines()]
    assert [r["phase"] for r in log if r.get("event") == "quarantine"] == ["moved", "restored"]


def test_a_symlink_is_moved_as_a_link_and_its_target_is_untouched(tmp_path):
    target = tmp_path / "opt-ghdl"
    target.write_bytes(b"real binary")
    target.chmod(0o700)
    d = tmp_path / "bin"
    d.mkdir()
    link = d / "ghdl"
    link.symlink_to(target)
    h = real_host(tmp_path, unowned(str(link), str(target)))
    quarantine.move(h, cand(str(link)), lambda s: None)
    assert not os.path.lexists(link) and target.read_bytes() == b"real binary"
    (entry,) = quarantine.entries(h.env)
    quarantine.restore(h, entry, lambda s: None)
    assert link.is_symlink() and os.readlink(link) == str(target)
    assert stat.S_IMODE(target.stat().st_mode) == 0o700  # restore never chmods through a link


# ------------------------------------------------------------------ refusals
def test_a_package_owned_file_is_never_moved(tmp_path):
    path = make_file(tmp_path)
    run = FakeRunner()
    run.add(Result(("dpkg", "-S", path), 0, f"ghdl-mcode: {path}\n", ""))
    with pytest.raises(quarantine.QuarantineError, match="owned by a package"):
        quarantine.move(real_host(tmp_path, run), cand(path), lambda s: None)
    assert os.path.exists(path) and quarantine.entries(real_host(tmp_path, run).env) == []


def test_a_link_into_a_package_is_never_moved(tmp_path):
    target = tmp_path / "packaged"
    target.write_bytes(b"x")
    link = tmp_path / "ghdl"
    link.symlink_to(target)
    run = unowned(str(link))
    run.add(Result(("dpkg", "-S", str(target)), 0, f"ghdl-gcc: {target}\n", ""))
    with pytest.raises(quarantine.QuarantineError, match="which a package owns"):
        quarantine.move(real_host(tmp_path, run), cand(str(link)), lambda s: None)
    assert link.is_symlink()


def test_a_directory_or_a_missing_file_is_refused(tmp_path):
    h = real_host(tmp_path, FakeRunner())
    with pytest.raises(quarantine.QuarantineError, match="directory"):
        quarantine.move(h, cand(str(tmp_path)), lambda s: None)
    with pytest.raises(quarantine.QuarantineError, match="gone"):
        quarantine.move(h, cand(str(tmp_path / "nope")), lambda s: None)
    assert h.runner.calls == []  # refused before even asking dpkg


def test_a_failed_sudo_move_leaves_the_file_and_no_quarantine(tmp_path, monkeypatch):
    path = make_file(tmp_path)
    run = unowned(path)
    monkeypatch.setattr(quarantine.os, "access", lambda p, m: False)
    h = real_host(tmp_path, run)
    target_dir = tmp_path / "log" / "quarantine"
    # the stamp is unknown in advance: answer any sudo mv with a failure
    real_run = run.run

    def fake(argv, **kw):
        if argv[:2] == ["sudo", "mv"]:
            return Result(tuple(argv), 1, "", "sudo: a password is required\n")
        return real_run(argv, **kw)

    run.run = fake
    with pytest.raises(quarantine.QuarantineError, match="sudo mv .* failed"):
        quarantine.move(h, cand(path), lambda s: None)
    assert os.path.exists(path)
    assert not target_dir.exists() or list(target_dir.iterdir()) == []


def test_restore_refuses_to_overwrite_a_new_file(tmp_path):
    path = make_file(tmp_path)
    h = real_host(tmp_path, unowned(path))
    quarantine.move(h, cand(path), lambda s: None)
    open(path, "wb").write(b"a newer ghdl")
    (entry,) = quarantine.entries(h.env)
    with pytest.raises(quarantine.QuarantineError, match="exists again"):
        quarantine.restore(h, entry, lambda s: None)
    assert open(path, "rb").read() == b"a newer ghdl" and quarantine.entries(h.env)


def test_restore_refuses_a_file_changed_in_quarantine(tmp_path):
    path = make_file(tmp_path)
    h = real_host(tmp_path, unowned(path))
    qdir = quarantine.move(h, cand(path), lambda s: None)
    (qdir / "ghdl").write_bytes(b"tampered")
    (entry,) = quarantine.entries(h.env)
    with pytest.raises(quarantine.QuarantineError, match="SHA-256 differs"):
        quarantine.restore(h, entry, lambda s: None)
    assert not os.path.lexists(path)


# ------------------------------------------------------------------ the CLI
def args(command, **kw):
    return SimpleNamespace(quarantine_command=command, json=kw.get("json", False),
                           id=kw.get("id"), yes=kw.get("yes", False))  # fmt: skip


def test_list_and_restore_from_the_cli(tmp_path):
    path = make_file(tmp_path)
    h = real_host(tmp_path, unowned(path))
    out = io.StringIO()
    assert quarantine.run(args("list"), h, out) == 0 and "Nothing is quarantined." in out.getvalue()
    qdir = quarantine.move(h, cand(path), lambda s: None)
    out = io.StringIO()
    assert quarantine.run(args("list", json=True), h, out) == 0
    (e,) = json.loads(out.getvalue())["entries"]
    assert e["id"] == qdir.name and e["path"] == path
    assert quarantine.run(args("restore", id="no-such"), h, io.StringIO()) == quarantine.EXIT_USAGE
    assert quarantine.run(args("restore"), h, io.StringIO()) == quarantine.EXIT_REFUSED  # no tty
    assert not os.path.lexists(path)
    h.tty = True
    assert quarantine.run(args("restore"), h, io.StringIO(), ask=lambda q: "n") == 4
    assert quarantine.run(args("restore", yes=True), h, io.StringIO()) == 0
    assert os.path.exists(path)
    assert quarantine.run(args("restore", yes=True), h, io.StringIO()) == quarantine.EXIT_PROBLEMS


def test_the_quarantine_command_is_wired_into_the_cli(tmp_path, capsys):
    h = host(*machines.FAULTS["F2"](), tmp_path, "full-24.04")
    out = io.StringIO()
    assert cli.main(["quarantine", "list"], h, out) == 0
    assert "Nothing is quarantined." in out.getvalue()
    with pytest.raises(SystemExit):
        cli.main(["quarantine"], h, io.StringIO())  # an ACTION is required
