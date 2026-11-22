#!/usr/bin/env python3
"""Run eval/run_install.sh for each case and write eval/install/results.md.

    python3 eval/install_matrix.py [CASE ...]     # default: every case below
    python3 eval/install_matrix.py --summarize    # rewrite results.md from the saved logs

Each case's full output is kept in eval/install/<case>.log; its last line
("RESULT {...}") is the summary the table is built from.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "install"
# case: (image, profile, fault, what it shows)
CASES = {
    "empty-24.04-analog": ("empty-24.04", "analog", "", "Gate 6: analog from nothing"),
    "empty-26.04-analog": ("empty-26.04", "analog", "", "analog from nothing, 26.04"),
    "empty-24.04-full": ("empty-24.04", "full", "", "full from nothing"),
    "empty-24.04-analog-oracle": (
        "empty-24.04",
        "analog",
        "",
        "analog from nothing, then the oracle's simulation and kicad flows",
    ),
    "empty-24.04-full-oracle": (
        "empty-24.04",
        "full",
        "",
        "full from nothing, then every oracle flow and eSim's own doctor",
    ),
    "empty-26.04-full-oracle": (
        "empty-26.04",
        "full",
        "",
        "full from nothing on 26.04 (beyond eSim 2.6's tested releases), every oracle flow",
    ),
    "F3-repair": ("full-24.04", "full", "F3", "mcode GHDL switched back"),
    "F8-repair": ("full-24.04", "full", "F8", "lost NGHDL_HOME restored"),
    "F13-repair": ("full-24.04", "full", "F13", "missing QtSvg reinstalled"),
}


def run(case: str) -> None:
    image, profile, fault, _ = CASES[case]
    OUT.mkdir(exist_ok=True)
    start = time.monotonic()
    env = dict(os.environ)
    if case.endswith("-full-oracle"):
        env["ORACLE_FLOWS"] = "simulation nghdl dcosim ngveri kicad gui"
        env["ESIM_DOCTOR"] = "1"
    elif case.endswith("-oracle"):
        env["ORACLE_FLOWS"] = "simulation kicad"
    with (OUT / f"{case}.log").open("w") as log:
        proc = subprocess.run(
            ["bash", str(HERE / "run_install.sh"), image, profile, *([fault] if fault else [])],
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=5400,
            env=env,
        )
    print(f"{case:22} rc={proc.returncode} {time.monotonic() - start:6.0f} s", flush=True)


def result(case: str) -> dict | None:
    path = OUT / f"{case}.log"
    if not path.exists():
        return None
    lines = [ln for ln in path.read_text(errors="replace").splitlines() if ln.startswith("RESULT ")]
    return json.loads(lines[-1][len("RESULT ") :]) if lines else {"error": "no RESULT line"}


def summarize() -> None:
    rows = [
        "# Install runs (T6.3)",
        "",
        "Each row is one fresh container (`eval/run_install.sh IMAGE PROFILE [FAULT]`):",
        "install with `--yes`, then `status`, then the same install again. Repair runs",
        "start from esimtm/full-24.04 with the eval fault applied, and end with the",
        "oracle (`eval/oracle.sh`, eSim's real flows). Full output: `eval/install/<case>.log`.",
        "",
        "| Case | What | Install exit | Install time | Profile tools after | Rerun | Each action logged once | Oracle after |",  # noqa: E501
        "|---|---|---|---|---|---|---|---|",
    ]
    sys.path.insert(0, str(HERE.parent / "src"))
    from esimtm.manifest import load_manifest

    profiles = load_manifest().profiles
    for case, (_, profile, _, what) in CASES.items():
        r = result(case)
        if r is None:
            rows.append(f"| {case} | {what} | not run | | | | | |")
            continue
        if "error" in r or r.get("fault_apply_failed"):
            rows.append(f"| {case} | {what} | {r} | | | | | |")
            continue
        after = r.get("after") or {}
        bad = [f"{t} {s}" for t, s in after.items()
               if t in profiles[profile] and s not in ("OK", "TOO_NEW")]  # fmt: skip
        after_text = f"all {len(profiles[profile])} OK" if not bad else "not OK: " + ", ".join(bad)
        rerun = "nothing to do" if r["second_noop"] else f"exit {r['second_rc']}, NOT a no-op"
        oracle = r.get("oracle") or {}
        flows = [k for k in oracle if k != "reasons"]
        oracle_text = (
            "-" if not flows
            else ", ".join(f"{k} {oracle[k]}" for k in flows)
        )  # fmt: skip
        if r.get("doctor_rc") is not None:
            oracle_text += f"; eSim doctor exit {r['doctor_rc']}"
        if r.get("ngveri_on_tree_rc") is not None:
            oracle_text += f"; NgVeri pipeline on ~/eSim exit {r['ngveri_on_tree_rc']}"
        minutes = f"{r['install_seconds'] // 60} min {r['install_seconds'] % 60} s"
        rows.append(
            f"| {case} | {what} | {r['install_rc']} | {minutes} | {after_text} | {rerun}"
            f" | {'yes' if r['each_action_once'] else 'NO'} | {oracle_text} |"
        )
    rows += ["", "## Actions and their times", ""]
    for case in CASES:
        r = result(case)
        if not r or "action_seconds" not in r:
            continue
        parts = ", ".join(f"{t} {s:.0f} s" for t, s in r["action_seconds"].items() if s)
        rows.append(f"- **{case}**: {parts or 'no actions'}")
    (OUT / "results.md").write_text("\n".join(rows) + "\n")
    print(f"wrote {OUT / 'results.md'}")


def main(argv: list[str]) -> int:
    if argv != ["--summarize"]:
        for case in argv or list(CASES):
            run(case)
    summarize()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
