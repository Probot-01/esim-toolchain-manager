#!/usr/bin/env python3
"""Gate 7: the use-emulating checks against every development fault, in fresh containers.

For each case (H0, H1, F1-F15) a new esimtm/full-24.04:d86c189 container
applies eval/faults/<case>.sh, then runs `esimtm --json status` and
`esimtm --json status --deep` (timed). The gate:

  * every check passes on H0 and H1;
  * on each fault, the check(s) named in MATCHING fail.

eval/gate7/results.md then compares four verdicts per case: eSim's doctor
(the Phase 1 report, eval/doctor/<case>.txt), `esimtm status`,
`esimtm status --deep`, and the oracle (eval/oracle_truth.json).

    python3 eval/gate7.py [CASE ...]        # exit 1 if the gate fails
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "eval" / "gate7"
DEBCACHE = Path(os.environ.get("DEBCACHE", Path.home() / "esimtm-debcache"))
sys.path.insert(0, str(REPO / "src"))

from esimtm.doctor_adapter import parse_report  # noqa: E402

CASES = ["H0", "H1", *[f"F{i}" for i in range(1, 16)]]
# The check(s) that must fail on each fault: the tool use that the fault breaks.
MATCHING = {
    "F1": {"ngspice", "codemodels"},  # ngspice removed
    "F2": {"ghdl"},  # mcode ghdl in /usr/local/bin
    "F3": {"ghdl"},  # ghdl-mcode picked by the wrapper
    "F4": {"ghdl"},  # ghdl-llvm without libLLVM
    "F5": {"icarus"},  # apt iverilog, no libvvp
    "F6": {"verilator"},  # Verilator 4 ahead on PATH
    "F8": {"codemodels"},  # apt ngspice instead of the NGHDL build
    "F10": {"verilator"},  # verilator removed
    "F11": {"codemodels"},  # ivlng truncated
    "F12": {"codemodels"},  # ghdl.cm deleted
    "F13": {"python"},  # QtSvg missing
    "F15": {"verilator"},  # make removed: NgVeri cannot build
}
SCRIPT = """
set -u
bash /esimtm/eval/faults/{case}.sh > /tmp/fault.log 2>&1 || {{ echo FAULT_APPLY_FAILED; exit 3; }}
python3 -m esimtm --json status > /tmp/status.json
s=$(date +%s.%N)
python3 -m esimtm --json status --deep > /tmp/deep.json
e=$(date +%s.%N)
python3 -c 'import json,sys; print(json.dumps({{
  "status": json.load(open("/tmp/status.json")), "deep": json.load(open("/tmp/deep.json")),
  "deep_seconds": float(sys.argv[2]) - float(sys.argv[1])}}))' "$s" "$e"
"""


def run_case(case: str) -> dict:
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{REPO}:/esimtm:ro",
            "-v",
            f"{DEBCACHE}:/oracle/debs:ro",
            "-e",
            "PYTHONPATH=/esimtm/src",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "ESIMTM_HOME=/tmp/esimtm",
            "esimtm/full-24.04:d86c189",
            "bash",
            "-c",
            SCRIPT.format(case=case),
        ],  # fmt: skip
        capture_output=True,
        text=True,
        timeout=900,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"{case}: rc {proc.returncode}: {proc.stdout[-300:]} {proc.stderr[-500:]}"
        )
    return json.loads(proc.stdout.strip().splitlines()[-1])


def problems(doc: dict) -> dict[str, str]:
    return {t["tool"]: t["state"] for t in doc["tools"] if not t["healthy"]}


def checks(doc: dict) -> dict[str, dict]:
    return {c["check"]: c for c in doc.get("checks", [])}


def gate_failures(case: str, res: dict) -> list[str]:
    cs = checks(res["deep"])
    out = []
    if case in ("H0", "H1"):
        out += [f"{case}: check {n} failed on a healthy machine: {c['message']}"
                for n, c in cs.items() if not c["ok"]]  # fmt: skip
    for name in MATCHING.get(case, ()):
        if cs[name]["ok"]:
            out.append(f"{case}: check {name} passed, but the fault breaks it")
    return out


def doctor_text(case: str) -> str:
    bad = [f.key for f in parse_report((REPO / "eval" / "doctor" / f"{case}.txt").read_text())
           if not f.ok]  # fmt: skip
    return "all OK" if not bad else "flags " + ", ".join(bad)


def oracle_text(case: str) -> str:
    truth = json.loads((REPO / "eval" / "oracle_truth.json").read_text())["truth"]
    broken = [flow for flow, v in truth.get(case, {}).items() if v != "pass"]
    return "all pass" if not broken else "breaks " + ", ".join(broken)


def states_text(states: dict[str, str]) -> str:
    return "all OK" if not states else ", ".join(f"{t} {s}" for t, s in states.items())


def write(results: dict[str, dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    names = [n for n, _, _ in __import__("esimtm.verify", fromlist=["CHECKS"]).CHECKS]
    lines = [
        "# Gate 7 results",
        "",
        "Every case ran in a fresh `esimtm/full-24.04:d86c189` container: the eval fault",
        "script, then `esimtm --json status` and `esimtm --json status --deep`.",
        "Written by `eval/gate7.py`. Doctor = eSim's `esim --doctor` in Phase 1",
        "(`eval/doctor/`); oracle = eSim's real flows (`eval/oracle_truth.json`).",
        "",
        "## Each check on each case",
        "",
        "`pass` / `FAIL`; `-` = the tool is not installed, so the check could not run.",
        "**Bold** = the check this fault must break (the gate).",
        "",
        "| Case | " + " | ".join(names) + " | --deep time |",
        "|---|" + "---|" * len(names) + "---|",
    ]
    for case, res in results.items():
        cs = checks(res["deep"])
        cells = []
        for n in names:
            c = cs.get(n)
            cell = "-" if c is None or not c["ran"] else ("pass" if c["ok"] else "FAIL")
            cells.append(f"**{cell}**" if n in MATCHING.get(case, ()) else cell)
        lines.append(f"| {case} | " + " | ".join(cells) + f" | {res['deep_seconds']:.1f} s |")
    lines += [
        "",
        "## Four verdicts per case",
        "",
        "| Case | eSim doctor | esimtm status | esimtm status --deep | oracle |",
        "|---|---|---|---|---|",
    ]
    for case, res in results.items():
        lines.append(
            f"| {case} | {doctor_text(case)} | {states_text(problems(res['status']))}"
            f" | {states_text(problems(res['deep']))} | {oracle_text(case)} |"
        )
    lines += ["", "## Messages of the checks that failed", ""]
    for case, res in results.items():
        for n, c in checks(res["deep"]).items():
            if c["ran"] and not c["ok"]:
                lines.append(f"- **{case} / {n}**: {c['message']}")
    (OUT / "results.md").write_text("\n".join(lines) + "\n")


def main(argv: list[str]) -> int:
    results, failures = {}, []
    for case in argv or CASES:
        start = time.monotonic()
        res = run_case(case)
        results[case] = res
        bad = gate_failures(case, res)
        failures += bad
        print(f"{case:4} {time.monotonic() - start:5.1f} s  deep {res['deep_seconds']:4.1f} s  "
              f"{'ok' if not bad else 'GATE FAIL'}", flush=True)  # fmt: skip
    write(results)
    for f in failures:
        print("  " + f)
    print(f"report: {OUT.relative_to(REPO)}/results.md")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
