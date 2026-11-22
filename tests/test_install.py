"""esimtm install: refusals, dry run, confirmation, a full repair, failure and rollback.

All with FakeRunner, so nothing is installed: the tests check which commands
would run, in what order, and what is logged.
"""

import io
import json
import re
from dataclasses import replace

import machines
import pytest
from check_fakes import CheckRunner
from corpus import ENV, results, world
from test_cli import platform_of

from esimtm import cli, installer
from esimtm.log import ActionLog
from esimtm.planner import (
    APT_UPDATE,
    Action,
    ConfigEdit,
    Kind,
    Plan,
    apt_install,
    apt_purge,
)
from esimtm.platform import PlatformInfo, Support, parse_os_release
from esimtm.runner import FakeRunner, Result, load_fixture


@pytest.fixture(autouse=True)
def _no_checks_after_install(request, monkeypatch):
    """Most tests here are about the plan's commands; the checks have their own tests."""
    if "with_checks" not in request.keywords:
        monkeypatch.setattr(cli, "run_deep_checks", lambda snap, host, tools=None: snap)


def make_host(fs, run, tmp_path, image="full-24.04", **kw):
    env = {**ENV, "ESIMTM_HOME": str(tmp_path / "log")}
    return cli.Host(fs, run, env, platform_of(image), width=100, **kw)


def install(host, *extra, ask=None):
    out = io.StringIO()
    if ask is not None:
        orig = installer.cmd_install

        def patched(*a, **k):
            return orig(*a, ask=ask, **k)

        installer.cmd_install, saved = patched, orig
        try:
            code = cli.main(["install", *extra], host, out)
        finally:
            installer.cmd_install = saved
    else:
        code = cli.main(["install", *extra], host, out)
    return code, out.getvalue()


def changing_calls(run):
    return [c for c in run.calls if c[:1] == ("sudo",) or c[:1] == ("./install-nghdl.sh",)]


def test_refused_on_an_unsupported_platform(tmp_path, capsys):
    fs, run = world("full-24.04")
    host = make_host(fs, run, tmp_path)
    release_file = machines.FIXTURES.parent / "tests" / "data" / "platform" / "fedora-41.os-release"
    fedora = parse_os_release(release_file.read_text())
    host.platform = PlatformInfo(fedora, Support.UNSUPPORTED_PLATFORM, False, False, None, None,
                                 "x86_64")  # fmt: skip
    assert install(host, "--profile", "full", "--yes")[0] == 4
    assert "not supported on Fedora" in capsys.readouterr().err
    assert changing_calls(run) == []


def test_refused_as_root_and_without_a_terminal(tmp_path, capsys):
    fs, run = machines.f3()
    host = make_host(fs, run, tmp_path)
    host.platform = replace(host.platform, root=True)
    assert install(host, "--profile", "full", "--yes")[0] == 4
    assert "refusing to run as root" in capsys.readouterr().err
    host.platform = replace(host.platform, root=False)
    assert install(host, "--profile", "full")[0] == 4  # not a TTY, no --yes
    assert "rerun with --yes" in capsys.readouterr().err
    assert changing_calls(run) == []


def test_dry_run_prints_the_plan_and_changes_nothing(tmp_path):
    fs, run = machines.f3()
    code, text = install(make_host(fs, run, tmp_path), "--profile", "full", "--dry-run")
    assert code == 0 and "switch-variant ghdl" in text and changing_calls(run) == []
    out = io.StringIO()
    cli.main(
        ["--json", "install", "--profile", "full", "--dry-run"], make_host(fs, run, tmp_path), out
    )
    js = out.getvalue()
    doc = json.loads(js)
    assert doc["dry_run"] and doc["plan"]["actions"][0]["kind"] == "switch-variant"


def test_nothing_to_install_on_a_healthy_machine(tmp_path):
    fs, run = world("full-24.04")
    code, text = install(make_host(fs, run, tmp_path), "--profile", "full", "--yes")
    assert code == 0 and "Nothing to install." in text and changing_calls(run) == []


def test_declining_the_prompt_changes_nothing(tmp_path):
    fs, run = machines.f3()
    host = make_host(fs, run, tmp_path, tty=True)
    code, text = install(host, "--profile", "full", ask=lambda prompt: "n")
    assert code == 4 and "Cancelled" in text and changing_calls(run) == []


class F3Repair(FakeRunner):
    """The F3 machine, where purging ghdl-mcode makes /usr/bin/ghdl pick gcc again
    (the full-24.04 capture's banner from then on)."""

    def run(self, argv, timeout=None, env=None, cwd=None):
        if tuple(argv) == apt_purge(("ghdl", "ghdl-mcode")):
            self.add(load_fixture(machines.FIXTURES / "full-24.04" / "usr_bin_ghdl_--version.json"))
        return super().run(argv, timeout, env, cwd)


def f3_repair_runner():
    run = F3Repair(results("full-24.04", "full-24.04+F3"))
    for argv in (APT_UPDATE, apt_purge(("ghdl", "ghdl-mcode")), apt_install(("ghdl-llvm",))):
        run.add(Result(argv, 0, "ok\n", ""))
    return run


def test_f3_repair_runs_the_plan_logs_it_and_reports_ok(tmp_path):
    fs, _ = machines.f3()
    run = f3_repair_runner()
    host = make_host(fs, run, tmp_path)
    code, text = install(host, "--profile", "full", "--yes")
    assert code == 0, text
    assert changing_calls(run) == [apt_purge(("ghdl", "ghdl-mcode")), APT_UPDATE,
                                   apt_install(("ghdl-llvm",))]  # fmt: skip
    assert "[1/1] switch-variant ghdl" in text and "After installing:" in text
    assert "8 tools: 8 OK." in text
    log = ActionLog.for_env(host.env).read()
    actions = [r for r in log if r.get("event") == "action"]
    assert [(r["phase"], r["tools"]) for r in actions] == [("start", ["ghdl"]), ("end", ["ghdl"])]
    assert actions[1]["ok"] is True and log[-1]["command"] == "install"
    assert log[-1]["tools"]["ghdl"] == "OK" and log[-1]["exit_code"] == 0


def test_fallback_is_used_when_the_tool_is_still_broken(tmp_path):
    fs, run = machines.f3()
    for argv in (APT_UPDATE, apt_purge(("ghdl", "ghdl-mcode")), apt_install(("ghdl-llvm",)),
                 apt_install(("ghdl-gcc",))):  # fmt: skip
        run.add(Result(argv, 0, "", ""))
    code, text = install(make_host(fs, run, tmp_path), "--profile", "full", "--yes")
    assert apt_install(("ghdl-gcc",)) in run.calls and "trying ghdl-gcc" in text
    assert code == 1  # the fake machine never changes: still WRONG_VARIANT afterwards
    out = io.StringIO()
    cli.main(["--json", "install", "--profile", "full", "--yes"], make_host(fs, run, tmp_path), out)
    doc = json.loads(out.getvalue())
    assert doc["exit_code"] == 1 and doc["after"]["ghdl"] == "WRONG_VARIANT"
    assert doc["ran"][0]["ok"] is True and doc["failed"] is None


def test_a_failed_step_stops_rolls_back_and_exits_3(tmp_path, monkeypatch):
    cfg = tmp_path / "config.ini"
    cfg.write_text("[NGHDL]\nRELEASE = r\n")
    purge = apt_purge(("ngspice",))
    plan = Plan(
        "full",
        "24.04",
        ("ngspice-nghdl", "make"),
        (
            Action(
                Kind.FIX_PATH,
                ("ngspice-nghdl",),
                "config",
                "r",
                edit=ConfigEdit(str(cfg), "NGHDL", "NGHDL_HOME", "/b"),
                after=(purge,),
            ),
            Action(Kind.INSTALL, ("make",), "apt", "r", commands=(apt_install(("make",)),)),
        ),  # fmt: skip
        (),
    )
    monkeypatch.setattr(installer, "build_plan", lambda *a: plan)
    fs, run = world("full-24.04")
    run.add(Result(purge, 100, "E: dpkg was interrupted\n", ""))
    host = make_host(fs, run, tmp_path)
    code, text = install(host, "--profile", "full", "--yes")
    assert code == 3
    assert "install failed: exit code 100: E: dpkg was interrupted" in text
    assert "failing command: sudo env DEBIAN_FRONTEND=noninteractive" in text
    assert f"rolled back: {cfg}" in text and "Nothing after this step was run." in text
    assert cfg.read_text() == "[NGHDL]\nRELEASE = r\n"  # the edit was undone
    assert apt_install(("make",)) not in run.calls
    backups = list((tmp_path / "log" / "backups").iterdir())
    assert len(backups) == 1 and backups[0].read_text() == "[NGHDL]\nRELEASE = r\n"
    end = [r for r in ActionLog.for_env(host.env).read() if r.get("phase") == "end"]
    assert end[0]["ok"] is False and end[0]["rolled_back"] == [str(cfg)]
    out = io.StringIO()
    cli.main(["--json", "install", "--profile", "full", "--yes"], host, out)
    assert json.loads(out.getvalue())["failed"]["command"] == list(purge)


def test_venv_is_created_after_the_python_packages(tmp_path, monkeypatch):
    venv = str(tmp_path / "env")
    plan = Plan("full", "24.04", ("python-pyqt6",), (
        Action(Kind.INSTALL, ("python-pyqt6",), "apt", "r",
               commands=(apt_install(("python3-venv",)),), venv=venv),
    ), ())  # fmt: skip
    monkeypatch.setattr(installer, "build_plan", lambda *a: plan)
    fs, run = world("full-24.04")
    make = ("python3", "-m", "venv", "--system-site-packages", venv)
    for argv in (APT_UPDATE, apt_install(("python3-venv",)), make):
        run.add(Result(argv, 0, "", ""))
    install(make_host(fs, run, tmp_path), "--profile", "full", "--yes")
    assert run.calls.index(make) > run.calls.index(apt_install(("python3-venv",)))


def test_esim_pip_pins_go_into_the_new_venv_and_a_failure_only_warns(tmp_path, monkeypatch):
    # install-eSim.sh installs PIP_PINS into the venv; each is optional (IE:857-866)
    venv = str(tmp_path / "env")
    pins = ("watchdog>=3.0", "volare>=0.20.6,<0.21")
    plan = Plan("full", "24.04", ("python-pyqt6",), (
        Action(Kind.INSTALL, ("python-pyqt6",), "apt", "r",
               commands=(apt_install(("python3-venv",)),), venv=venv, pip=pins),
    ), ())  # fmt: skip
    monkeypatch.setattr(installer, "build_plan", lambda *a: plan)
    fs, run = world("full-24.04")
    make = ("python3", "-m", "venv", "--system-site-packages", venv)
    ok, bad = (f"{venv}/bin/pip", "install", pins[0]), (f"{venv}/bin/pip", "install", pins[1])
    for argv in (APT_UPDATE, apt_install(("python3-venv",)), make, ok):
        run.add(Result(argv, 0, "", ""))
    run.add(Result(bad, 1, "", "no network"))
    code, text = install(make_host(fs, run, tmp_path), "--profile", "full", "--yes")
    assert run.calls.index(make) < run.calls.index(ok) < run.calls.index(bad)
    assert code != 3 and f"warning: pip install {pins[1]} failed (exit 1)" in text


def test_a_new_eSim_venv_is_planned_with_the_manifest_pip_pins(tmp_path):
    from esimtm.manifest import load_manifest

    pins = tuple(load_manifest().tools["python-pyqt6"].get("pip_pins"))
    assert any("pyhdlparser" in p for p in pins)  # hdlparse: NgVeri imports it
    fs, run = world("empty-24.04")
    out = io.StringIO()
    cli.main(["--json", "plan", "--profile", "full"], make_host(fs, run, tmp_path), out)
    (venv_action,) = [a for a in json.loads(out.getvalue())["plan"]["actions"]
                      if a["tools"] == ["python-pyqt6"]]  # fmt: skip
    assert tuple(venv_action["pip"]) == pins


def test_a_failing_plain_command_is_reported(tmp_path, monkeypatch):
    ln = ("sudo", "ln", "-sf", "/b/ngspice", "/usr/bin/ngspice")
    plan = Plan("full", "24.04", ("ngspice-nghdl",), (
        Action(Kind.FIX_PATH, ("ngspice-nghdl",), "config", "r",
               edit=ConfigEdit(str(tmp_path / "c.ini"), "NGHDL", "K", "v"), after=(ln,)),
    ), ())  # fmt: skip
    monkeypatch.setattr(installer, "build_plan", lambda *a: plan)
    fs, run = world("full-24.04")
    run.add(Result(ln, 1, "", "ln: permission denied\n"))
    code, text = install(make_host(fs, run, tmp_path), "--profile", "full", "--yes")
    assert code == 3 and "failing command: sudo ln -sf" in text
    assert not (tmp_path / "c.ini").exists()  # created by the edit, removed by the rollback


@pytest.mark.parametrize("answer", ["y", "YES"])
def test_confirming_the_prompt_runs_it(tmp_path, answer):
    fs, _ = machines.f3()
    run = f3_repair_runner()
    code, _ = install(make_host(fs, run, tmp_path, tty=True), "--profile", "full",
                      ask=lambda p: answer)  # fmt: skip
    assert code == 0 and apt_purge(("ghdl", "ghdl-mcode")) in run.calls


def test_plan_command_is_logged(tmp_path):
    fs, run = machines.f3()
    host = make_host(fs, run, tmp_path)
    cli.main(["plan", "--profile", "full"], host, io.StringIO())
    assert ActionLog.for_env(host.env).read()[-1]["command"] == "plan"


class F3RepairChecks(CheckRunner):
    def run(self, argv, timeout=None, env=None, cwd=None):
        if tuple(argv) == apt_purge(("ghdl", "ghdl-mcode")):
            self.add(load_fixture(machines.FIXTURES / "full-24.04" / "usr_bin_ghdl_--version.json"))
        return super().run(argv, timeout, env, cwd)


@pytest.mark.with_checks
@pytest.mark.parametrize(("fail", "code"), [((), 0), ({"ghdl"}, 1)])
def test_checks_run_after_install(tmp_path, fail, code):
    fs, _ = machines.f3()
    run = F3RepairChecks(f3_repair_runner(), fail)
    got, text = install(
        make_host(fs, run, tmp_path, clock=lambda: 0.0), "--profile", "full", "--yes"
    )
    assert got == code and "Use-emulating checks:" in text
    if fail:
        assert "ghdl           BROKEN" in text and "check ghdl failed" in text


def test_log_shows_install_steps(tmp_path):
    """Found by the fresh-clone rehearsal: `esimtm log` after an install crashed on the
    per-action records, whose `tools` is a list."""
    fs, _ = machines.f3()
    run = f3_repair_runner()
    host = make_host(fs, run, tmp_path)
    install(host, "--profile", "full", "--yes")
    out = io.StringIO()
    assert cli.main(["log", "--tail", "10"], host, out) == 0
    text = out.getvalue()
    assert "step 1  switch-variant ghdl: started" in text
    assert re.search(r"step 1  switch-variant ghdl: ok \([0-9.]+ s\)", text)
    assert "esimtm install --profile full --yes  all OK" in text
    failed = {"event": "action", "phase": "end", "n": 2, "kind": "install", "tools": ["make"]}
    ActionLog.for_env(host.env).write({**failed, "ok": False, "error": "boom"})
    out = io.StringIO()
    cli.main(["log", "--tail", "1"], host, out)
    assert "step 2  install make: FAILED: boom" in out.getvalue()


def test_ctrl_c_during_a_step_rolls_back_and_exits_3(tmp_path, monkeypatch):
    """Found by the audit: Ctrl-C during an install used to escape with a traceback and
    left this run's config edits in place."""
    cfg = tmp_path / "config.ini"
    cfg.write_text("[NGHDL]\nRELEASE = r\n")
    purge = apt_purge(("ngspice",))
    plan = Plan("full", "24.04", ("ngspice-nghdl",), (
        Action(Kind.FIX_PATH, ("ngspice-nghdl",), "config", "r",
               edit=ConfigEdit(str(cfg), "NGHDL", "NGHDL_HOME", "/b"), after=(purge,)),
    ), ())  # fmt: skip
    monkeypatch.setattr(installer, "build_plan", lambda *a: plan)

    class Interrupted(FakeRunner):
        def stream(self, argv, on_line, timeout=None, env=None, cwd=None):
            raise KeyboardInterrupt

    fs, run = world("full-24.04")
    code, text = install(make_host(fs, Interrupted(run._results), tmp_path), "--profile", "full",
                         "--yes")  # fmt: skip
    assert code == 3 and "interrupted (Ctrl-C)" in text and f"rolled back: {cfg}" in text
    assert cfg.read_text() == "[NGHDL]\nRELEASE = r\n"
