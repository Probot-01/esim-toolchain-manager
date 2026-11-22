#!/usr/bin/env python3
"""The development-set evaluation (Phase 10, T10.3). Rerunnable: eval/run_eval.sh.

1. Detection: for every case (H0, H1, F1-F15) and run (default 3), a fresh
   esimtm/full-24.04 container applies the fault and runs eval/eval_case.py
   (every baseline and esimtm ablation). Raw output: eval/results/raw/.
2. Repair: for every fault that breaks a flow, eval/run_install.sh
   full-24.04 full <F>: install --yes, status, install again (idempotency),
   then the oracle.
3. Runtime: in a fresh H0 container, `esimtm status` and `status --deep`,
   5 times each; the median is reported.
4. Scoring (eval/score.py) -> eval/results/dev.json and dev.md.

    python3 eval/eval_matrix.py [--runs 3] [--skip-repairs] [--score-only]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RAW = HERE / "results" / "raw"
DEBCACHE = Path(os.environ.get("DEBCACHE", Path.home() / "esimtm-debcache"))
IMAGE = "esimtm/full-24.04:d86c189"
CASES = ["H0", "H1", *[f"F{i}" for i in range(1, 16)]]
sys.path.insert(0, str(HERE))

import score  # noqa: E402

CHECKER_LABELS = {
    "B0": "B0 naive (which + --version + min)",
    "B1": "B1 2025 tool (approximation)",
    "B2": "B2 eSim's doctor",
    "esimtm-deep": "esimtm status --deep (full)",
    "esimtm-status": "esimtm status (no checks)",
    "deep-no-gaps": "full, no gap rules",
    "status-no-gaps": "no checks, no gap rules",
    "deep-no-provenance": "full, no provenance",
    "deep-with-adapter": "full, with the doctor adapter",
}
DOCKER = ["docker", "run", "--rm", "-v", f"{REPO}:/esimtm:ro", "-v", f"{DEBCACHE}:/oracle/debs:ro",
          "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "ESIMTM_HOME=/tmp/esimtm"]  # fmt: skip


def truth() -> dict[str, list[str]]:
    data = json.loads((HERE / "oracle_truth.json").read_text())["truth"]
    return {case: [f for f, v in flows.items() if v != "pass"] for case, flows in data.items()}


def detect(case: str, run: int) -> None:
    script = (f"bash /esimtm/eval/faults/{case}.sh > /tmp/fault.log 2>&1 || exit 3; "
              "python3 /esimtm/eval/eval_case.py")  # fmt: skip
    proc = subprocess.run([*DOCKER, IMAGE, "bash", "-c", script], capture_output=True,
                          text=True, timeout=900)  # fmt: skip
    if proc.returncode != 0:
        raise RuntimeError(f"{case} run {run}: rc {proc.returncode}: {proc.stderr[-500:]}")
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"{case}.run{run}.json").write_text(proc.stdout.strip().splitlines()[-1] + "\n")


def repair(case: str) -> None:
    log = RAW / f"repair-{case}.log"
    with log.open("w") as fh:
        subprocess.run(["bash", str(HERE / "run_install.sh"), "full-24.04", "full", case],
                       stdout=fh, stderr=subprocess.STDOUT, timeout=5400)  # fmt: skip


QUARANTINE_CASES = {"F2": "ghdl", "F6": "verilator"}  # unowned-file faults: their tool


def repair_quarantine(case: str) -> None:
    """install --quarantine-unowned, the oracle, then quarantine restore: the fault must
    come back (eval/run_install.sh step 8a says how that is judged)."""
    log = RAW / f"repair-quarantine-{case}.log"
    env = {**os.environ, "INSTALL_FLAGS": "--quarantine-unowned", "QUARANTINE_RESTORE": "1"}
    with log.open("w") as fh:
        subprocess.run(["bash", str(HERE / "run_install.sh"), "full-24.04", "full", case],
                       stdout=fh, stderr=subprocess.STDOUT, timeout=5400, env=env)  # fmt: skip


RUNTIME = r"""
python3 - <<'PY'
import json, subprocess, time
out = {}
for name, argv in (("status", ["python3", "-m", "esimtm", "status"]),
                   ("status --deep", ["python3", "-m", "esimtm", "status", "--deep"])):
    times = []
    for _ in range(5):
        t = time.monotonic()
        subprocess.run(argv, env={"PYTHONPATH": "/esimtm/src", "HOME": "/home/esim",
                       "PATH": "/usr/local/bin:/usr/bin:/bin", "ESIMTM_HOME": "/tmp/e",
                       "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True)
        times.append(time.monotonic() - t)
    out[name] = times
print(json.dumps(out))
PY
"""


def runtime() -> None:
    proc = subprocess.run([*DOCKER, IMAGE, "bash", "-c", RUNTIME], capture_output=True,
                          text=True, timeout=600)  # fmt: skip
    (RAW / "runtime.json").write_text(proc.stdout.strip().splitlines()[-1] + "\n")


def repair_result(case: str, prefix: str = "repair") -> dict | None:
    path = RAW / f"{prefix}-{case}.log"
    if not path.exists():
        return None
    lines = [ln for ln in path.read_text(errors="replace").splitlines() if ln.startswith("RESULT ")]
    return json.loads(lines[-1][7:]) if lines else {"error": "no RESULT line"}


def build(runs: int) -> dict:
    t = truth()
    results: dict = {"runs": runs, "cases": {}, "checkers": {}, "repairs": {}, "runtime": {},
                     "repairs_quarantine": {}}  # fmt: skip
    for case in CASES:
        per_checker = {}
        for name in CHECKER_LABELS:
            outs, errors, reasons = [], [], []
            for run in range(1, runs + 1):
                path = RAW / f"{case}.run{run}.json"
                if not path.exists():
                    continue
                r = json.loads(path.read_text())[name]
                h0 = json.loads((RAW / f"H0.run{run}.json").read_text())[name]
                outs.append(score.outcome(case, t[case], r, h0))
                errors.append(r["error"] is not None)
                reasons.append(r["flagged"])
            final, flaky = score.summarize(outs) if outs else ("not run", False)
            per_checker[name] = {"outcome": final, "runs": outs, "flaky": flaky,
                                 "crashed_runs": sum(errors),
                                 "flagged": reasons[0] if reasons else {}}  # fmt: skip
        results["cases"][case] = {"broken_flows": t[case], "checkers": per_checker}
    for name in CHECKER_LABELS:
        tally = {o: 0 for o in score.OUTCOMES}
        for case in CASES:
            o = results["cases"][case]["checkers"][name]["outcome"]
            tally[o] = tally.get(o, 0) + 1
        flaky = [c for c in CASES if results["cases"][c]["checkers"][name]["flaky"]]
        results["checkers"][name] = {"tally": tally, "flaky_cases": flaky}
    same = []
    for path in sorted(RAW.glob("*.run*.json")):
        data = json.loads(path.read_text())
        same.append(data["esimtm-deep"]["flagged"] == data["deep-with-adapter"]["flagged"])
    results["adapter_identical"] = {"runs_compared": len(same), "identical": sum(same)}
    for case in score.CULPRIT:
        r = repair_result(case)
        if r is not None:
            results["repairs"][case] = r
    for case in QUARANTINE_CASES:
        r = repair_result(case, "repair-quarantine")
        if r is not None:
            results["repairs_quarantine"][case] = r
    rt = RAW / "runtime.json"
    if rt.exists():
        times = json.loads(rt.read_text())
        results["runtime"] = {
            k: {"median_s": round(statistics.median(v), 2), "all_s": [round(x, 2) for x in v]}
            for k, v in times.items()
        }
    results["flows"] = flow_agreement(runs)
    return results


ORACLE_FLOWS = ("simulation", "nghdl", "dcosim", "ngveri", "kicad", "gui")


def flow_agreement(runs: int) -> dict:
    """Per-flow agreement with the oracle (plan C4): a checker predicts a flow broken when
    it flags any tool the flow needs (manifest [flows]); compared with the oracle's verdict
    for that flow, over every case and run."""
    sys.path.insert(0, str(REPO / "src"))
    from esimtm.flows import flow_tools
    from esimtm.manifest import load_manifest

    needs = {f: flow_tools(e) for f, e in load_manifest().flows.items()}
    raw_truth = json.loads((HERE / "oracle_truth.json").read_text())["truth"]
    out = {}
    for name in CHECKER_LABELS:
        tally = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        per_flow = {f: dict(tally) for f in ORACLE_FLOWS}
        for case in CASES:
            for run in range(1, runs + 1):
                path = RAW / f"{case}.run{run}.json"
                if not path.exists():
                    continue
                r = json.loads(path.read_text())[name]
                flagged = set() if r["error"] else set(r["flagged"])
                own = None if r["error"] else r.get("flows_blocked")
                for flow in ORACLE_FLOWS:
                    # esimtm reports flows itself (C4); the baselines report tools only,
                    # so for them a flow is predicted broken when a tool it needs is flagged
                    predicted = (
                        (flow in own) if own is not None else bool(flagged & set(needs[flow]))
                    )
                    actual = raw_truth[case][flow] != "pass"
                    key = ("tp" if actual else "fp") if predicted else ("fn" if actual else "tn")
                    tally[key] += 1
                    per_flow[flow][key] += 1
        out[name] = {"total": tally, "per_flow": per_flow}
    return out


def write_md(res: dict) -> str:
    breaking = [c for c in CASES if res["cases"][c]["broken_flows"]]
    harmless = [c for c in CASES if not res["cases"][c]["broken_flows"]]
    n, h = len(breaking), len(harmless)
    lines = [
        "# Evaluation: development set",
        "",
        "Written by `eval/eval_matrix.py` (rerun: `eval/run_eval.sh`).",
        f"{res['runs']} runs of every case, each in a fresh `esimtm/full-24.04:d86c189`",
        "container. Ground truth: the oracle",
        "(`eval/oracle_truth.json`, eSim's real flows). Outcomes and their rules:",
        "`eval/score.py`. A crash never counts as a detection.",
        "",
        f"The development set: {n} faults that break at least one flow"
        f" ({', '.join(breaking)}) and {h} cases that break none ({', '.join(harmless)}).",
        "",
        "## Outcomes per checker",
        "",
        f"| Checker | caught (of {n}) | vague | missed | false alarms (of {h}) | flaky cases |",
        "|---|---|---|---|---|---|",
    ]
    for name, label in CHECKER_LABELS.items():
        t = res["checkers"][name]["tally"]
        flaky = res["checkers"][name]["flaky_cases"]
        lines.append(
            f"| {label} | {t['caught']} of {n} | {t['vague']} | {t['missed']} |"
            f" {t['false alarm']} of {h} | {', '.join(flaky) or 'none'} |"
        )
    head = "| Case | Oracle breaks | " + " | ".join(CHECKER_LABELS) + " |"
    a = res.get("adapter_identical", {})
    lines += [
        "",
        "The doctor adapter never changes a state, by design (it is shown next to",
        "esimtm's verdict). Measured: the full system's flagged tools and reasons were",
        f"identical with and without the adapter in {a.get('identical')} of"
        f" {a.get('runs_compared')} runs.",
    ]
    fl = res.get("flows", {})
    if fl:
        lines += [
            "",
            "## Per-flow agreement with the oracle",
            "",
            "A checker predicts a flow broken when it flags a tool the flow needs (manifest",
            "`[flows]`). Counted over every case, run and oracle flow"
            f" ({len(CASES)} cases x {res['runs']} runs x 6 flows):",
            "",
            "| Checker | broken, predicted broken | broken, predicted ready (missed) |"
            " ready, predicted broken (false alarm) | ready, predicted ready |",
            "|---|---|---|---|---|",
        ]
        for name, label in CHECKER_LABELS.items():
            t = fl[name]["total"]
            lines.append(f"| {label} | {t['tp']} | {t['fn']} | {t['fp']} | {t['tn']} |")
        full = fl["esimtm-deep"]["per_flow"]
        lines += ["", "esimtm status --deep, per flow:", "",
                  "| Flow | broken, predicted broken | missed | false alarm"
                  " | ready, predicted ready |",
                  "|---|---|---|---|---|"]  # fmt: skip
        for flow, t in full.items():
            lines.append(f"| {flow} | {t['tp']} | {t['fn']} | {t['fp']} | {t['tn']} |")
    lines += ["", "## Per case", "", head, "|---|---|" + "---|" * len(CHECKER_LABELS)]
    for case in CASES:
        c = res["cases"][case]
        cells = []
        for name in CHECKER_LABELS:
            r = c["checkers"][name]
            cell = r["outcome"] + (" (flaky)" if r["flaky"] else "")
            cells.append(cell + (" (crash)" if r["crashed_runs"] else ""))
        lines.append(f"| {case} | {', '.join(c['broken_flows']) or 'nothing'} | " +
                     " | ".join(cells) + " |")  # fmt: skip
    lines += ["", "## What each checker said when it was not right", ""]
    for case in CASES:
        for name, r in res["cases"][case]["checkers"].items():
            if r["outcome"] in ("vague", "false alarm"):
                said = "; ".join(f"{t}: {why[:140]}" for t, why in r["flagged"].items())
                lines.append(f"- **{case}, {CHECKER_LABELS[name]}** ({r['outcome']}): {said}")
    lines += ["", "## Repair (esimtm install --profile full --yes, then the oracle)", "",
              "| Fault | install exit | time | profile tools after | rerun | oracle after |",
              "|---|---|---|---|---|---|"]  # fmt: skip
    for case in score.CULPRIT:
        r = res["repairs"].get(case)
        if r is None:
            lines.append(f"| {case} | not run | | | | |")
            continue
        if "error" in r or r.get("fault_apply_failed"):
            lines.append(f"| {case} | {r} | | | | |")
            continue
        bad = [f"{t} {s}" for t, s in (r.get("after") or {}).items() if s not in ("OK", "TOO_NEW")]
        oracle = r.get("oracle") or {}
        broke = [k for k, v in oracle.items() if k != "reasons" and v != "pass"]
        lines.append(
            f"| {case} | {r['install_rc']} | {r['install_seconds']} s |"
            f" {'all OK' if not bad else ', '.join(bad)} |"
            f" {'nothing to do' if r['second_noop'] else 'NOT a no-op'} |"
            f" {'all flows pass' if not broke else 'still broken: ' + ', '.join(broke)} |"
        )
    lines += [
        "",
        "Without the flag, F2 and F6 are not repaired on purpose: the culprit is a file no",
        "package owns (`/usr/local/bin/ghdl`, `/usr/local/bin/verilator`). esimtm names it",
        "as a manual step and never deletes it (planner, D13), so install exits 1 and the",
        "flow stays broken until the user moves the file.",
    ]
    lines += write_quarantine_md(res)
    if res["runtime"]:
        lines += ["", "## Runtime (healthy full-24.04, 5 runs each)", ""]
        for k, v in res["runtime"].items():
            lines.append(f"- `esimtm {k}`: median {v['median_s']} s (runs: {v['all_s']})")
    lines += ["", "## Held-out set", "",
              "**Not run yet.** The held-out faults are written separately (T10.1), only after",
              "Gate 7, by someone who has not seen esimtm's checks. Their results will go here,",
              "kept apart from the development set above.", ""]  # fmt: skip
    return "\n".join(lines)


def _broke(oracle: dict) -> list[str]:
    return [k for k, v in (oracle or {}).items() if k != "reasons" and v != "pass"]


def write_quarantine_md(res: dict) -> list[str]:
    q = res.get("repairs_quarantine") or {}
    plain = {c: r for c, r in res["repairs"].items() if "error" not in r}
    fixed = [c for c, r in plain.items() if not _broke(r.get("oracle"))]
    lines = ["", "## Repair with `--quarantine-unowned` (F2, F6), then `quarantine restore`", "",
             "| Fault | install exit | oracle after | rerun | restore exit | after restore |",
             "|---|---|---|---|---|---|"]  # fmt: skip
    for case in QUARANTINE_CASES:
        r = q.get(case)
        if r is None or "error" in r or r.get("fault_apply_failed"):
            lines.append(f"| {case} | {'not run' if r is None else r} | | | | |")
            continue
        after = _broke(r.get("oracle"))
        ar = r.get("after_restore") or {}
        tool = QUARANTINE_CASES[case]
        state = (ar.get("states") or {}).get(tool, "?")
        back = ar.get("fault_checks_rc") == 0 and state not in ("OK", "TOO_NEW", "?")
        lines.append(
            f"| {case} | {r['install_rc']} |"
            f" {'all flows pass' if not after else 'still broken: ' + ', '.join(after)} |"
            f" {'nothing to do' if r['second_noop'] else 'NOT a no-op'} | {r['restore_rc']} |"
            f" {'fault back' if back else 'fault NOT back'}: the fault's own checks"
            f" exit {ar.get('fault_checks_rc')}, {tool} {state} |"
        )
    q_fixed = [c for c, r in q.items() if "error" not in r and not _broke(r.get("oracle"))]
    total = len(score.CULPRIT)
    lines += ["", f"Repaired (the oracle passes every flow afterwards): {len(fixed)} of {total}"
              f" without the flag; {len(set(fixed) | set(q_fixed))} of {total} with"
              " `--quarantine-unowned`, which moves the unowned file aside instead of"
              " deleting it (`esimtm quarantine restore` puts it back byte-identical).",
              "", "After restore the fault is judged by the fault script's own closing checks",
              "and `status --deep`, not by a second oracle run: in one container a second",
              "oracle run fails nghdl and ngveri even on a healthy machine (control run).",]
    return lines


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--skip-repairs", action="store_true")
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("cases", nargs="*")
    args = ap.parse_args(argv)
    if not args.score_only:
        for run in range(1, args.runs + 1):
            for case in args.cases or CASES:
                start = time.monotonic()
                detect(case, run)
                print(f"detect {case:4} run {run}  {time.monotonic() - start:5.1f} s", flush=True)
        if not args.skip_repairs:
            for case in score.CULPRIT:
                start = time.monotonic()
                repair(case)
                print(f"repair {case:4}  {time.monotonic() - start:6.1f} s", flush=True)
            for case in QUARANTINE_CASES:
                start = time.monotonic()
                repair_quarantine(case)
                print(f"repair {case:4} --quarantine-unowned  {time.monotonic() - start:6.1f} s",
                      flush=True)  # fmt: skip
        runtime()
    res = build(args.runs)
    out = HERE / "results"
    (out / "dev.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n")
    (out / "dev.md").write_text(write_md(res))
    print(f"wrote {out / 'dev.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
