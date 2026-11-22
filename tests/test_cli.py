"""The CLI against fixture machines: golden text and JSON, exit codes, layouts, the log.

Golden files live in tests/golden/<case>.<command>.<txt|json>. They are the
real CLI's output for machines rebuilt from the captured corpus
(tests/corpus.py), with eSim's doctor answered from the real Phase 1 reports
in eval/doctor/. Regenerate after an intended change with:

    ESIMTM_UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_cli.py
and review the diff.
"""

import io
import json
import os
from pathlib import Path

import pytest
from corpus import ENV, results, world

from esimtm import cli
from esimtm.doctor_adapter import Adapter, parse_report, run_doctor
from esimtm.log import ActionLog
from esimtm.platform import PlatformInfo, Support, parse_os_release, support_for

GOLDEN = Path(__file__).resolve().parent / "golden"
DOCTOR = Path(__file__).resolve().parent.parent / "eval" / "doctor"
UPDATE = os.environ.get("ESIMTM_UPDATE_GOLDEN") == "1"

# case -> (fixture dirs, saved doctor report or None)
CASES = {
    "empty-24.04": (("empty-24.04",), None),
    "analog-24.04": (("analog-24.04",), None),
    "full-24.04": (("full-24.04",), "H0"),
    "F3": (("full-24.04", "full-24.04+F3"), "F3"),
    "F13": (("full-24.04", "full-24.04+F13"), "F13"),
}


def platform_of(image: str) -> PlatformInfo:
    osr = parse_os_release(results(image)[("cat", "/etc/os-release")].stdout)
    return PlatformInfo(osr, support_for(osr), False, False, None, None, "x86_64")


def host_for(case: str, tmp_path: Path, width: int = 120, **kw) -> cli.Host:
    dirs, report = CASES[case]
    fs, run = world(*dirs)

    def doctor(tree):
        if report is None:
            return run_doctor(tree)  # no tree here: ADAPTER_UNAVAILABLE
        return Adapter(True, parse_report((DOCTOR / f"{report}.txt").read_text()), tree=tree)

    env = {**ENV, "ESIMTM_HOME": str(tmp_path / "log")}
    return cli.Host(fs, run, env, platform_of(dirs[0]), doctor=doctor, width=width, **kw)


def run_cli(argv, host):
    out = io.StringIO()
    code = cli.main(argv, host, out)
    return code, out.getvalue()


def check_golden(name: str, text: str) -> None:
    path = GOLDEN / name
    if UPDATE:
        GOLDEN.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing golden {path.name}: run with ESIMTM_UPDATE_GOLDEN=1"
    assert text == path.read_text(encoding="utf-8"), f"{path.name} differs"


EXPECTED_EXIT = {"empty-24.04": 1, "analog-24.04": 1, "full-24.04": 0, "F3": 1, "F13": 1}


@pytest.mark.parametrize("case", list(CASES))
@pytest.mark.parametrize("command", ["status", "doctor"])
def test_golden_text(case, command, tmp_path):
    code, text = run_cli([command], host_for(case, tmp_path))
    assert code == EXPECTED_EXIT[case]
    check_golden(f"{case}.{command}.txt", text)


@pytest.mark.parametrize("case", list(CASES))
@pytest.mark.parametrize("command", ["status", "doctor"])
def test_golden_json(case, command, tmp_path):
    code, text = run_cli(["--json", command], host_for(case, tmp_path))
    data = json.loads(text)
    assert data["schema_version"] == 1 and data["exit_code"] == code == EXPECTED_EXIT[case]
    assert [t["tool"] for t in data["tools"]] == list(cli.load_manifest().install_order)
    check_golden(f"{case}.{command}.json", text)


def test_full_is_all_ok_and_f3_names_mcode(tmp_path):
    _, full = run_cli(["status"], host_for("full-24.04", tmp_path))
    assert "8 tools: 8 OK." in full and "Run `esimtm doctor`" not in full
    _, f3 = run_cli(["doctor"], host_for("F3", tmp_path))
    assert "ghdl           WRONG_VARIANT   OK           NO" in f3
    assert "sudo apt purge ghdl-mcode" in f3


def test_f13_doctor_has_no_gui_check(tmp_path):
    _, text = run_cli(["doctor"], host_for("F13", tmp_path))
    assert "python-pyqt6   BROKEN          no check     -" in text


def test_narrow_terminal_switches_to_list_layout(tmp_path):
    _, text = run_cli(["status"], host_for("F3", tmp_path, width=60))
    assert "ghdl: WRONG_VARIANT" in text and "  path: /usr/bin/ghdl" in text
    assert "TOOL" not in text
    check_golden("F3.status.narrow.txt", text)


def test_wide_table_wraps_reasons_within_width(tmp_path):
    _, text = run_cli(["status"], host_for("analog-24.04", tmp_path, width=100))
    table = text.split("\n\n")[1].splitlines()
    assert table[0].startswith("TOOL") and all(len(line) <= 100 for line in table)


def test_colour_only_on_a_tty_without_no_color(tmp_path):
    _, plain = run_cli(["status"], host_for("F3", tmp_path))
    assert "\033[" not in plain
    _, colored = run_cli(["status"], host_for("F3", tmp_path, tty=True))
    assert "\033[31mWRONG_VARIANT" in colored and "\033[32mOK" in colored
    host = host_for("F3", tmp_path, tty=True)
    host.env = {**host.env, "NO_COLOR": "1"}
    assert "\033[" not in run_cli(["status"], host)[1]


def test_deep_runs_the_checks(tmp_path):
    from check_fakes import CheckRunner

    h = host_for("full-24.04", tmp_path, clock=lambda: 0.0)
    h.runner = CheckRunner(h.runner)
    code, text = run_cli(["status", "--deep"], h)
    assert code == 0 and "Use-emulating checks:" in text
    data = json.loads(run_cli(["--json", "status", "--deep"], h)[1])
    assert len(data["checks"]) == 7 and data["notes"] == []


def test_bad_manifest_is_a_usage_error(tmp_path, capsys):
    bad = tmp_path / "bad.toml"
    bad.write_text("not toml [")
    code, _ = run_cli(["--manifest", str(bad), "status"], host_for("full-24.04", tmp_path))
    assert code == cli.EXIT_USAGE and "invalid manifest" in capsys.readouterr().err


def test_manifest_override_is_used(tmp_path):
    custom = tmp_path / "m.toml"
    custom.write_text(cli.DEFAULT_MANIFEST.read_text())
    code, text = run_cli(
        ["--json", "--manifest", str(custom), "status"], host_for("full-24.04", tmp_path)
    )
    assert code == 0 and json.loads(text)["manifest"]["path"] == str(custom)


def test_usage_errors_exit_2():
    with pytest.raises(SystemExit) as exc:
        cli.main(["nonsense"])
    assert exc.value.code == 2


def test_every_command_is_logged_and_log_shows_it(tmp_path):
    host = host_for("F3", tmp_path)
    run_cli(["status"], host)
    run_cli(["--json", "doctor"], host)
    records = ActionLog.for_env(host.env).read()
    assert [r["argv"] for r in records] == [["status"], ["--json", "doctor"]]
    first = records[0]
    assert first["tools"]["ghdl"] == "WRONG_VARIANT" and first["exit_code"] == 1
    assert first["platform"] == "ubuntu 24.04 x86_64" and first["esim"] == "found 2.6"
    assert "env" not in first and "HOME" not in json.dumps(first)
    code, text = run_cli(["log", "--tail", "1"], host)
    assert code == 0 and text.count("\n") == 1
    assert "exit 1  esimtm --json doctor  problems: ghdl=WRONG_VARIANT" in text
    data = json.loads(run_cli(["--json", "log"], host)[1])
    assert len(data["entries"]) == 2  # the log command itself is not logged


def test_log_empty_and_bad_tail(tmp_path, capsys):
    host = host_for("full-24.04", tmp_path)
    assert run_cli(["log"], host) == (
        0,
        f"No entries yet in {tmp_path / 'log' / 'actions.jsonl'}.\n",
    )
    assert run_cli(["log", "--tail", "0"], host)[0] == cli.EXIT_USAGE


def test_unwritable_log_only_warns(tmp_path, capsys):
    host = host_for("full-24.04", tmp_path)
    blocker = tmp_path / "file"
    blocker.write_text("x")
    host.env = {**host.env, "ESIMTM_HOME": str(blocker / "sub")}
    assert run_cli(["status"], host)[0] == 0
    assert "cannot write the action log" in capsys.readouterr().err


def test_no_command_prints_help():
    out = io.StringIO()
    assert cli.main([], out=out) == 0 and "usage: esimtm" in out.getvalue()


def test_header_without_os_release_and_with_findings(tmp_path):
    host = host_for("empty-24.04", tmp_path)
    host.platform = PlatformInfo(None, Support.UNSUPPORTED_PLATFORM, True, False, None, None, "x")
    host.fs.add("/home/esim/.esim/config.ini", "[eSim]\neSim_HOME = /gone\n")
    _, text = run_cli(["status"], host)
    assert (
        text.startswith("esimtm 0.1.0")
        and "unknown OS, x, support: unsupported-platform, WSL" in text
    )
    assert "note: /home/esim/.esim/config.ini sets eSim_HOME = /gone" in text


def test_next_step_for_every_state():
    from esimtm.classifier import Evidence, State, ToolState

    def step(tool, state, reason="r", path="/usr/local/bin/x"):
        return cli.next_step(ToolState(tool, state, reason, Evidence(path=path)))

    assert step("make", State.OK) == ""
    assert "ghdl-gcc" in step("ghdl", State.BROKEN)
    assert "No rebuild" in step("ngspice-nghdl", State.WRONG_VARIANT, "Restore NGHDL_HOME; x")
    assert "purge ngspice" in step("ngspice-nghdl", State.SHADOWED)
    assert "install-nghdl.sh" in step("ngspice-nghdl", State.MISSING)
    assert "libvvp" in step("iverilog", State.WRONG_VARIANT)
    assert "install-eSim.sh" in step("python-pyqt6", State.MISSING)
    assert "qtsvg" in step("python-pyqt6", State.BROKEN)
    assert "/usr/local/bin/x" in step("verilator", State.SHADOWED)
    assert "by hand" in step("verilator", State.UNKNOWN_VERSION)
    assert "KiCad 9" in step("kicad", State.OUTDATED)
    assert "apt install verilator" in step("verilator", State.OUTDATED)


def test_real_host_defaults(monkeypatch):
    host = cli.Host.real()
    assert host.columns > 0 and isinstance(host.color, bool)


def test_windows_is_refused_with_a_clear_message(monkeypatch, capsys):
    monkeypatch.setattr(cli.os, "name", "nt")
    assert cli.main(["status"]) == cli.EXIT_REFUSED
    assert "Windows is not supported" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:  # --version still answers
        cli.main(["--version"])
    assert exc.value.code == 0


def test_old_python_gets_a_clear_message():
    import subprocess
    import sys

    code = ("import sys; sys.version_info = (3, 10, 9, 'final', 0); "
            "sys.path.insert(0, 'src'); import esimtm")  # fmt: skip
    root = Path(__file__).resolve().parent.parent
    proc = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert proc.returncode == 1 and "needs Python 3.11 or newer; this is Python 3.10" in proc.stderr
