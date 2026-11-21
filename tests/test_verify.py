"""verify: each use-emulating check passes on a healthy machine and fails, with a precise
message, the way its matching eval fault makes the real tool fail."""

import io
import json
import re
from dataclasses import replace
from pathlib import Path

import machines
import pytest
from check_fakes import CheckRunner
from corpus import ENV, world
from test_cli import platform_of

from esimtm import cli, verify
from esimtm.classifier import State
from esimtm.esim_locator import locate
from esimtm.manifest import load_manifest
from esimtm.probes import probe_all

M = load_manifest()
GOLDEN = Path(__file__).resolve().parent / "golden"
NAMES = [name for name, _, _ in verify.CHECKS]


def observe(fs, run):
    return probe_all(M, fs, run, ENV, locate(fs, run, ENV))


def results(machine=lambda: world("full-24.04"), fail=(), tools=None):
    fs, run = machine()
    run = CheckRunner(run, set(fail))
    return {
        r.name: r for r in verify.run_checks(observe(fs, run), run, fs, tools, lambda: 0.0)
    }, run


def test_every_check_passes_on_the_healthy_machine():
    got, run = results()
    assert list(got) == NAMES and all(r.ok and r.ran for r in got.values())
    assert (
        got["ngspice"].message == "RC step response within 1%: 3.1606 V at 1 ms, 4.3233 V at 2 ms"
    )
    assert got["ghdl"].command == ("/usr/bin/ghdl", "-e", "-Wl,stub.o", "t")
    assert got["icarus"].message == "testbench ran under vvp; libvvp.so loads"
    assert got["codemodels"].message.startswith("ghdl.cm loads in ngspice; ivlng.so loads")
    assert any("ivlng.so" in c[-1] for c in run.calls if "ctypes" in " ".join(c))
    assert not any("ivlng.vpi" in " ".join(c) for c in run.calls)  # cannot be loaded alone
    for r in got.values():
        assert r.seconds == 0.0


@pytest.mark.parametrize(
    ("check", "words"),
    [
        ("ngspice", "ngspice batch run failed (rc 1)"),
        ("codemodels", "could not load"),
        ("ghdl", "cannot link objects with -Wl"),
        ("verilator", "verilator --cc failed (rc 1): %Error: Verilator 4.038"),
        ("icarus", "loading"),
    ],
)
def test_each_check_fails_precisely(check, words):
    got, _ = results(fail={check})
    assert not got[check].ok and words in got[check].message
    assert all(r.ok for n, r in got.items() if n != check)
    assert got[check].rc is not None and got[check].command


def test_codemodels_exit_0_with_an_error_message_is_a_failure():
    got, _ = results(fail={"codemodels"})
    assert got["codemodels"].rc == 0 and "couldn't be loaded" in got["codemodels"].message


def test_fault_machines():
    def fail_of(machine):
        got, _ = results(machine)
        return {n for n, r in got.items() if not r.ok}

    assert fail_of(machines.f8) == {"codemodels"}  # apt ngspice: no code-model dir
    assert "no code-model directory" in results(machines.f8)[0]["codemodels"].message
    assert fail_of(machines.f5) == {"icarus"}  # apt iverilog: no libvvp
    assert "--enable-libvvp" in results(machines.f5)[0]["icarus"].message
    assert fail_of(machines.f13) == {"python"}
    assert "PyQt6.QtSvg" in results(machines.f13)[0]["python"].message
    f15 = results(machines.f15)[0]["verilator"]
    assert not f15.ok and "make is not installed" in f15.message


def test_missing_tools_are_not_run():
    got, run = results(lambda: world("empty-24.04"))
    assert all(not r.ran and not r.ok for r in got.values())
    assert got["kicad"].message == "kicad is not installed"
    assert not any("rc_lowpass.cir" in c for c in run.calls)


def test_profile_limits_the_checks():
    got, _ = results(tools=M.profiles["analog"])
    assert list(got) == ["ngspice", "codemodels", "kicad"]


def test_apply_checks_makes_the_tool_broken_and_keeps_the_old_state():
    fs, run = machines.f8()
    run = CheckRunner(run)
    h = cli.Host(fs, run, ENV, platform_of("full-24.04"))
    snap = cli.take_snapshot(M, h, with_doctor=False)
    before = snap.states["ngspice-nghdl"]
    cli.run_deep_checks(snap, h)
    after = snap.states["ngspice-nghdl"]
    assert after.state is State.BROKEN and after.reason.startswith("check codemodels failed:")
    assert after.also[0].state is before.state is State.WRONG_VARIANT
    fs, run = machines.f11()  # already BROKEN: the check's verdict joins `also`
    run = CheckRunner(run, {"codemodels"})
    h = cli.Host(fs, run, ENV, platform_of("full-24.04"))
    snap = cli.run_deep_checks(cli.take_snapshot(M, h, with_doctor=False), h)
    st = snap.states["ngspice-nghdl"]
    assert "damaged" in st.reason and st.also[-1].reason.startswith("check codemodels failed")


def host(machine, tmp_path, fail=()):
    fs, run = machine()
    env = {**ENV, "ESIMTM_HOME": str(tmp_path / "log")}
    return cli.Host(fs, CheckRunner(run, set(fail)), env, platform_of("full-24.04"), width=100,
                    clock=lambda: 0.0)  # fmt: skip


def golden(name, text):
    import os

    path = GOLDEN / name
    if os.environ.get("ESIMTM_UPDATE_GOLDEN") == "1":
        path.write_text(text, encoding="utf-8", newline="\n")
    assert text == path.read_text(encoding="utf-8"), f"{name} differs"


def test_verify_command_text_json_and_exit_codes(tmp_path):
    out = io.StringIO()
    assert cli.main(["verify"], host(lambda: world("full-24.04"), tmp_path), out) == 0
    golden("full-24.04.verify.txt", out.getvalue())
    out = io.StringIO()
    assert cli.main(["verify"], host(machines.f3, tmp_path, {"ghdl"}), out) == 1
    golden("F3.verify.txt", out.getvalue())
    out = io.StringIO()
    assert cli.main(["--json", "verify"], host(machines.f3, tmp_path, {"ghdl"}), out) == 1
    doc = json.loads(out.getvalue())
    assert doc["command"] == "verify" and doc["schema_version"] == 1
    ghdl = next(c for c in doc["checks"] if c["check"] == "ghdl")
    assert not ghdl["ok"] and ghdl["rc"] == 1 and ghdl["command"][-1] == "t"
    out = io.StringIO()
    empty = host(lambda: world("empty-24.04"), tmp_path)
    assert cli.main(["verify", "--profile", "analog"], empty, out) == 1  # nothing installed
    assert cli.main(["verify"], host(lambda: world("empty-24.04"), tmp_path), io.StringIO()) == 0


def test_status_deep_adds_checks_and_breaks_tools(tmp_path):
    out = io.StringIO()
    assert cli.main(["status", "--deep"], host(lambda: world("full-24.04"), tmp_path), out) == 0
    text = out.getvalue()
    assert "Use-emulating checks:" in text and text.count(" pass ") == 7
    golden("full-24.04.status.deep.txt", text)
    out = io.StringIO()
    assert cli.main(["status", "--deep"], host(machines.f13, tmp_path), out) == 1
    golden("F13.status.deep.txt", out.getvalue())
    out = io.StringIO()
    cli.main(["--json", "status", "--deep"], host(machines.f8, tmp_path), out)
    doc = json.loads(out.getvalue())
    ng = next(t for t in doc["tools"] if t["tool"] == "ngspice-nghdl")
    assert ng["state"] == "BROKEN" and ng["also"][0]["state"] == "WRONG_VARIANT"
    assert {c["check"]: c["ok"] for c in doc["checks"]}["codemodels"] is False


def test_render_checks_wraps_and_marks_skips():
    rs = [verify.CheckResult("kicad", "kicad", False, "kicad is not installed", ran=False),
          verify.CheckResult("ngspice", "ngspice-nghdl", False, "x " * 80, 1.25)]  # fmt: skip
    text = verify.render_checks(rs, 80)
    assert re.search(r"kicad\s+kicad\s+skipped", text) and "FAIL" in text
    assert all(len(line) <= 80 for line in text.splitlines())


def test_checks_against_real_files_with_the_real_runner(tmp_path):
    """The checks' own file handling, with tiny shell scripts standing in for the tools."""
    from esimtm.hostfs import HostFS
    from esimtm.runner import Runner

    ng = tmp_path / "ngspice"
    ng.write_text("#!/bin/sh\necho no data > vout.txt\n")
    ng.chmod(0o755)
    obs = observe(*world("full-24.04"))
    obs["ngspice-nghdl"] = replace(obs["ngspice-nghdl"], binary=str(ng))
    (r,) = verify.run_checks(obs, Runner(), HostFS(), ["ngspice-nghdl"])[:1]
    assert not r.ok and "no readable vout.txt" in r.message


def test_crash_and_error_line_messages():
    from esimtm.runner import Result

    assert verify._failure("loading x", Result(("a",), -7, "", "")) == (
        "loading x crashed with SIGBUS (the file is damaged or truncated)"
    )
    assert verify._failure("x", Result(("a",), -99, "", "")) == "x crashed with signal 99"
    res = Result(("a",), 3, "", "ghdl1-llvm: error while loading libLLVM\nexec error\nbye\n")
    expected = "ghdl -a failed (rc 3): ghdl1-llvm: error while loading libLLVM"
    assert verify._failure("ghdl -a", res) == expected
    assert verify._last_line(Result(("a",), 1, "", "")) == "rc 1"
