#!/usr/bin/env python3
# ruff: noqa: E501
"""Functional, failure-mode and JSON checks of the real esimtm CLI, in fresh containers.

Each scenario starts a new container, optionally applies an eval fault and a
setup step, runs one esimtm command line as a user would, and compares the
exit code and the output with what the scenario expects. Results go to
eval/audit/functional.md and functional.json.

    python3 eval/audit/functional.py [NAME ...]      # default: every scenario
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEBCACHE = Path(os.environ.get("DEBCACHE", Path.home() / "esimtm-debcache"))
REFS = Path(os.environ.get("ESIM_REFS", Path.home() / "refs" / "eSim"))
E = "PYTHONPATH=/esimtm/src python3 -m esimtm"
# apt and dpkg take the dpkg frontend lock with fcntl (lockf), not flock(1): hold it the same way.
J = "python3 /esimtm/eval/audit/json_check.py"


@dataclass
class Scenario:
    name: str
    what: str
    command: str
    expect_rc: int | tuple[int, ...]
    expect_text: tuple[str, ...] = ()
    forbid_text: tuple[str, ...] = ("Traceback",)
    image: str = "full-24.04"
    fault: str = ""
    setup: str = ""
    user: str = "esim"
    docker_args: tuple[str, ...] = ()
    timeout: int = 900
    after: str = ""  # a shell check run afterwards; must exit 0


S = Scenario
SCENARIOS = [
    S("status-healthy", "status on a working eSim 2.6", f"{E} status", 0, ("8 tools: 8 OK.",)),
    S("status-broken", "status on fault F3 (mcode GHDL)", f"{E} status", 1,
      ("WRONG_VARIANT", "NGHDL (GHDL) VHDL co-simulation  NOT READY"), fault="F3"),
    S("bad-profile", "plan with an unknown profile", f"{E} plan --profile bogus", 2,
      ("invalid choice",)),
    S("unknown-command", "an unknown subcommand", f"{E} frobnicate", 2, ("invalid choice",)),
    S("missing-manifest", "--manifest pointing nowhere", f"{E} --manifest /nope.toml status", 2,
      ("invalid manifest", "cannot read")),
    S("corrupt-manifest", "--manifest with broken TOML",
      f"printf 'x = [\\n' > /tmp/m.toml; {E} --manifest /tmp/m.toml status", 2,
      ("not valid TOML",)),
    S("cycle-manifest", "--manifest with a dependency cycle",
      f"{E} --manifest /esimtm/tests/data/manifests/broken-dependency-cycle.toml status", 2,
      ("cycle",)),
    S("unwritable-log", "ESIMTM_HOME that cannot be written", f"ESIMTM_HOME=/proc/esimtm {E} status",
      0, ("cannot write the action log",)),
    S("corrupt-log", "actions.jsonl with a garbage line",
      "mkdir -p ~/.esim-tm && printf 'garbage\\n{\"ts\": \"T\", \"argv\": [\"status\"], "
      "\"exit_code\": 0, \"tools\": {}}\\n' > ~/.esim-tm/actions.jsonl; "
      f"ESIMTM_HOME=$HOME/.esim-tm {E} log", 0, ("T  exit 0  esimtm status",)),
    S("log-bad-tail", "log --tail 0", f"{E} log --tail 0", 2, ("must be at least 1",)),
    S("corrupt-nghdl-config", "status with ~/.nghdl/config.ini made garbage",
      f"echo 'garbage without a section' > ~/.nghdl/config.ini; {E} status", (0, 1)),
    S("corrupt-nghdl-config-show", "config show with ~/.nghdl/config.ini made garbage",
      f"echo 'garbage without a section' > ~/.nghdl/config.ini; {E} config show", 1,
      ("nghdl",)),
    S("missing-nghdl-config", "status with ~/.nghdl/config.ini deleted",
      f"rm ~/.nghdl/config.ini; {E} status", 1, ("iverilog",)),
    S("missing-nghdl-config-apply", "config apply --yes with ~/.nghdl/config.ini deleted",
      f"rm ~/.nghdl/config.ini; {E} config apply --yes; {E} status", (0, 1),
      after="test -f ~/.nghdl/config.ini && grep -q NGHDL_HOME ~/.nghdl/config.ini"),
    S("no-tty-no-yes", "install without a terminal and without --yes",
      f"{E} install --profile full", 4, ("rerun with --yes",), fault="F3"),
    S("root-refused", "install as root", f"{E} install --profile full --yes", 4,
      ("refusing to run as root",), fault="F3", user="root"),
    S("root-allowed-dry-run", "install --allow-root --dry-run as root",
      f"{E} install --profile full --allow-root --dry-run", 0, fault="F3", user="root"),
    S("repair-f3", "install repairs F3", f"{E} install --profile full --yes", 0,
      ("[1/1] switch-variant ghdl", "8 tools: 8 OK."), fault="F3"),
    S("dpkg-lock-held", "install while another process holds the dpkg lock",
      f"(sudo python3 -c \"import fcntl, time; f = open('/var/lib/dpkg/lock-frontend', 'w'); fcntl.lockf(f, fcntl.LOCK_EX); time.sleep(400)\" &) ; sleep 2; "
      f"{E} install --profile full --yes", 3, ("held the package lock",), fault="F3"),
    S("no-network-install", "install with no network (needs a download)",
      f"{E} install --profile full --yes", 3, ("install failed",), fault="F13",
      docker_args=("--network", "none")),
    S("no-network-check-updates", "check-updates --refresh with no network",
      f"{E} check-updates --refresh", (0, 1, 3), docker_args=("--network", "none")),
    S("ctrl-c-rollback", "Ctrl-C while install waits on apt, after a config edit (F8)",
      f"(sudo python3 -c \"import fcntl, time; f = open('/var/lib/dpkg/lock-frontend', 'w'); fcntl.lockf(f, fcntl.LOCK_EX); time.sleep(400)\" &) ; sleep 2; "
      # foreground under timeout: a background job of a non-interactive shell ignores SIGINT
      f"PYTHONUNBUFFERED=1 timeout --preserve-status -s INT -k 30 10 env {E} install --profile full --yes > /tmp/i.out 2>&1; "
      "echo esimtm-rc=$?; cat /tmp/i.out; sleep 2; pgrep -a apt-get || echo no-apt-left", (0, 1, 3, 130),
      ("rolled back", "esimtm-rc=3", "no-apt-left"), fault="F8",
      after="! grep -q '^NGHDL_HOME' ~/.nghdl/config.ini"),
    S("low-disk-delegate", "eSim's installer refused when HOME has under 2 GB free",
      "mkdir -p ~/eSim && cp -r /in/eSim/nghdl /in/eSim/patches ~/eSim/ && "
      f"{E} install --profile analog --yes --esim-home ~/eSim", 3, ("eSim's simulator build needs 2 GB",),
      image="empty-24.04",
      setup="sudo apt-get update -qq >/dev/null && sudo apt-get install -y -qq --no-install-recommends python3 >/dev/null",
      docker_args=("--tmpfs", "/home/esim:size=1200m,uid=1000,gid=1000,mode=755",
                   "-v", f"{REFS}:/in/eSim:ro"), timeout=1800),
    S("verify-healthy", "verify on a working install", f"{E} verify", 0, ("7 of 7 checks passed",)),
    S("verify-broken", "verify on F13", f"{E} verify", 1, ("PyQt6.QtSvg",), fault="F13"),
    S("deep-broken", "status --deep on F11 (truncated ivlng)", f"{E} status --deep", 1,
      ("SIGBUS",), fault="F11"),
    S("arch-note", "status reports the platform", f"{E} --json status | python3 -c "
      "'import json,sys; d=json.load(sys.stdin); print(d[\"platform\"][\"arch\"])'", 0, ("x86_64",)),
    S("json-all", "--json output of every command against docs/json-schema.md",
      " && ".join([
          f"{E} --json status | {J} status", f"{E} --json status --deep | {J} status",
          f"{E} --json doctor | {J} doctor", f"{E} --json plan --profile full | {J} plan",
          f"{E} --json install --profile full --dry-run | {J} install",
          f"{E} --json verify | {J} verify", f"{E} --json log | {J} log",
          f"{E} --json config show | {J} config-show",
          f"{E} --json config apply --dry-run | {J} config-apply",
          f"{E} --json config rollback --list | {J} config-rollback",
          f"({E} --json check-updates; true) | {J} check-updates",
          f"{E} --json update --dry-run | {J} update",
      ]), 0, ("status: OK", "doctor: OK", "plan: OK", "install: OK", "verify: OK", "log: OK",
              "config-show: OK", "config-apply: OK", "config-rollback: OK", "check-updates: OK",
              "update: OK"), fault="F3"),
]  # fmt: skip


@dataclass
class Outcome:
    name: str
    what: str
    expected: str
    rc: int
    ok: bool
    seconds: float
    problems: list[str] = field(default_factory=list)
    tail: str = ""


def run(s: Scenario) -> Outcome:
    script = ["set +e"]
    if s.setup:
        script.append(s.setup)
    if s.fault:
        script.append(
            f"bash /esimtm/eval/faults/{s.fault}.sh > /tmp/fault.log 2>&1 || echo FAULT_FAILED"
        )
    script.append(f'( {s.command} ) > /tmp/out.txt 2>&1; rc=$?; cat /tmp/out.txt; echo "__RC=$rc"')
    if s.after:
        script.append(f"if {s.after}; then echo __AFTER=ok; else echo __AFTER=fail; fi")
    argv = ["docker", "run", "--rm", "-u", s.user, "-e", "COLUMNS=100", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-e", "ESIMTM_HOME=/tmp/esimtm-log", "-v", f"{REPO}:/esimtm:ro",
            "-v", f"{DEBCACHE}:/oracle/debs:ro", *s.docker_args, f"esimtm/{s.image}:d86c189",
            "bash", "-c", "\n".join(script)]  # fmt: skip
    if s.user == "root":  # root's HOME differs; give it the eSim user's files to look at
        argv[argv.index("bash")] = "bash"
    start = time.monotonic()
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=s.timeout)
    out = proc.stdout + proc.stderr
    seconds = round(time.monotonic() - start, 1)
    rc_line = [ln for ln in out.splitlines() if ln.startswith("__RC=")]
    rc = int(rc_line[-1][5:]) if rc_line else -1
    expected = s.expect_rc if isinstance(s.expect_rc, tuple) else (s.expect_rc,)
    problems = []
    if "FAULT_FAILED" in out:
        problems.append("fault script failed")
    if rc not in expected:
        problems.append(f"exit {rc}, expected {'/'.join(map(str, expected))}")
    for text in s.expect_text:
        if text not in out:
            problems.append(f"missing text: {text!r}")
    for text in s.forbid_text:
        if text in out:
            problems.append(f"unexpected text: {text!r}")
    if s.after and "__AFTER=ok" not in out:
        problems.append(f"after-check failed: {s.after}")
    body = "\n".join(ln for ln in out.splitlines() if not ln.startswith("__"))
    return Outcome(s.name, s.what, "/".join(map(str, expected)), rc, not problems, seconds,
                   problems, "\n".join(body.splitlines()[-12:]))  # fmt: skip


def main(argv: list[str]) -> int:
    chosen = [s for s in SCENARIOS if not argv or s.name in argv]
    results = []
    for s in chosen:
        o = run(s)
        results.append(o)
        print(f"{'PASS' if o.ok else 'FAIL'}  {o.name:28} exit {o.rc:>3} ({o.seconds:6.1f} s)"
              + ("" if o.ok else "  " + "; ".join(o.problems)), flush=True)  # fmt: skip
    old = {}
    path = HERE / "functional.json"
    if path.exists() and argv:
        old = {r["name"]: r for r in json.loads(path.read_text())}
    for o in results:
        old[o.name] = o.__dict__
    ordered = [old[s.name] for s in SCENARIOS if s.name in old]
    path.write_text(json.dumps(ordered, indent=2) + "\n")
    lines = ["# Functional and failure-mode checks (real CLI, fresh containers)", "",
             "Written by `eval/audit/functional.py`. Each row is one fresh container.", "",
             "| Scenario | What | Expected exit | Got | Result |", "|---|---|---|---|---|"]  # fmt: skip
    for r in ordered:
        res = "PASS" if r["ok"] else "FAIL: " + "; ".join(r["problems"])
        lines.append(f"| {r['name']} | {r['what']} | {r['expected']} | {r['rc']} | {res} |")
    (HERE / "functional.md").write_text("\n".join(lines) + "\n")
    return 0 if all(r["ok"] for r in ordered) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
