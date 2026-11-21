"""Runner: the single subprocess choke point. FakeRunner: fixtures instead of processes.

The Runner tests start tiny real processes with this Python interpreter. They
need no network and no tool beyond Python itself, and they are the only tests
that run a real subprocess, because testing the choke point needs one.
"""

import re
import sys
from pathlib import Path

import pytest

from esimtm.runner import (
    RC_NOT_EXECUTABLE,
    RC_NOT_FOUND,
    RC_TIMEOUT,
    FakeRunner,
    Result,
    Runner,
    UnknownCommand,
    load_fixture,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
PY = sys.executable


def test_runs_a_command_and_captures_both_streams():
    r = Runner().run([PY, "-c", "import sys; print('out'); print('err', file=sys.stderr)"])
    assert r.rc == 0 and r.ok and not r.timed_out
    assert r.stdout.strip() == "out" and r.stderr.strip() == "err"
    assert r.argv == (PY, "-c", "import sys; print('out'); print('err', file=sys.stderr)")


def test_nonzero_exit_is_reported_not_raised():
    r = Runner().run([PY, "-c", "raise SystemExit(3)"])
    assert r.rc == 3 and not r.ok


def test_lc_all_is_forced_to_c():
    r = Runner(env={"LC_ALL": "de_DE.UTF-8"}).run(
        [PY, "-c", "import os; print(os.environ['LC_ALL'])"], env={"LC_ALL": "fr_FR"}
    )
    assert r.stdout.strip() == "C"


def test_extra_env_is_passed():
    r = Runner().run([PY, "-c", "import os; print(os.environ['ESIMTM_X'])"], env={"ESIMTM_X": "1"})
    assert r.stdout.strip() == "1"


def test_timeout_gives_rc_124():
    r = Runner().run(
        [PY, "-c", "import time; print('started', flush=True); time.sleep(30)"], timeout=0.5
    )
    assert r.timed_out and r.rc == RC_TIMEOUT and not r.ok


def test_missing_binary_gives_rc_127():
    r = Runner().run(["esimtm-no-such-binary-xyz", "--version"])
    assert r.rc == RC_NOT_FOUND and not r.timed_out
    assert "not found" in r.stderr


def test_not_executable_gives_rc_126(tmp_path):
    script = tmp_path / "tool"
    script.write_text("#!/bin/sh\necho hi\n")
    script.chmod(0o644)
    r = Runner().run([str(script)])
    assert r.rc == RC_NOT_EXECUTABLE


def test_non_utf8_output_is_replaced_not_raised():
    r = Runner().run([PY, "-c", "import sys; sys.stdout.buffer.write(b'ver \\xff\\xfe 1.0\\n')"])
    assert r.rc == 0
    assert "�" in r.stdout and "1.0" in r.stdout


def test_empty_argv_is_rejected():
    with pytest.raises(ValueError):
        Runner().run([])


def test_result_output_joins_streams():
    assert Result(("vvp", "-V"), 0, "", "Icarus Verilog runtime version 14.0\n").output.startswith(
        "Icarus"
    )


def test_fake_runner_hit_from_fixtures():
    fake = FakeRunner.from_fixtures(FIXTURES / "full-24.04")
    r = fake.run(["ghdl", "--version"])
    assert r.rc == 0 and "GCC 13.3.0 code generator" in r.stdout
    assert fake.calls == [("ghdl", "--version")]


def test_fake_runner_replays_missing_binary_fixture():
    r = FakeRunner.from_fixtures(FIXTURES / "empty-24.04").run(["ngspice", "--version"])
    assert r.rc == RC_NOT_FOUND


def test_fake_runner_miss_raises():
    fake = FakeRunner.from_fixtures(FIXTURES / "empty-24.04")
    with pytest.raises(UnknownCommand) as exc:
        fake.run(["ngspice", "--no-such-flag"])
    assert exc.value.argv == ("ngspice", "--no-such-flag")


def test_fake_runner_later_directory_wins():
    fake = FakeRunner.from_fixtures(FIXTURES / "full-24.04", FIXTURES / "full-24.04+F3")
    assert "mcode" in fake.run(["ghdl", "--version"]).stdout


def test_fake_runner_manual_results():
    fake = FakeRunner(
        {("make", "--version"): Result(("make", "--version"), 0, "GNU Make 4.3\n", "")}
    )
    assert fake.run(("make", "--version")).stdout == "GNU Make 4.3\n"


def test_every_fixture_loads():
    files = sorted(FIXTURES.glob("*/*.json"))
    assert len(files) > 150
    for path in files:
        r = load_fixture(path)
        assert isinstance(r.rc, int) and r.argv


def test_no_subprocess_outside_runner():
    pkg = ROOT / "src" / "esimtm"
    offenders = [
        str(p.relative_to(ROOT))
        for p in pkg.rglob("*.py")
        if p.name != "runner.py" and re.search(r"\bsubprocess\b", p.read_text(encoding="utf-8"))
    ]
    assert offenders == [], f"subprocess used outside runner.py: {offenders}"
