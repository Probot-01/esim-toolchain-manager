#!/usr/bin/env python3
# ruff: noqa: E501
"""The held-out evaluation (Phase 10, T10.1 + T10.3): one run of every held-out fault.

For each eval/faults/heldout/HO*.sh, a fresh esimtm/full-24.04 container
applies the fault, runs every checker and ablation (eval/eval_case.py), then
the oracle (eval/oracle.sh) as ground truth. Checkers run first: the oracle's
NGHDL and NgVeri flows run `make install`, which can repair code models.
Scored with eval/score.py; written into the held-out section of
eval/results/dev.md and to eval/results/heldout.json.

    python3 eval/eval_heldout.py [--score-only]
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RAW = HERE / "results" / "raw"
FAULTS = HERE / "faults" / "heldout"
REFS = Path(os.environ.get("ESIM_REFS", Path.home() / "refs" / "eSim"))
DEBCACHE = Path(os.environ.get("DEBCACHE", Path.home() / "esimtm-debcache"))
sys.path.insert(0, str(HERE))

import eval_matrix  # noqa: E402
import score  # noqa: E402

SCRIPT = """
bash /esimtm/eval/faults/heldout/{case}.sh > /dev/null 2>&1 || {{ echo APPLY_FAILED; exit 3; }}
checkers=$(python3 /esimtm/eval/eval_case.py)
oracle=$(bash /oracle/eval/oracle.sh 2>/dev/null) || true
python3 -c 'import json,sys; print(json.dumps({{"checkers": json.loads(sys.argv[1]),
  "oracle": json.loads(sys.argv[2]) if sys.argv[2].startswith("{{") else {{"unparsed": sys.argv[2][-300:]}}}}))' "$checkers" "$oracle"
"""


def cases() -> list[str]:
    return sorted((p.stem for p in FAULTS.glob("HO*.sh")), key=lambda c: int(c[2:]))


def run(case: str) -> None:
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{REPO}:/esimtm:ro",
            "-v",
            f"{REFS}:/oracle/eSim:ro",
            "-v",
            f"{HERE}:/oracle/eval:ro",
            "-v",
            f"{DEBCACHE}:/oracle/debs:ro",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "ESIMTM_HOME=/home/esim/.esim-tm",
            eval_matrix.IMAGE,
            "bash",
            "-c",
            SCRIPT.format(case=case),
        ],  # fmt: skip
        capture_output=True,
        text=True,
        timeout=1200,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"{case}: rc {proc.returncode}: {proc.stdout[-300:]} {proc.stderr[-300:]}"
        )
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"heldout-{case}.json").write_text(proc.stdout.strip().splitlines()[-1] + "\n")


def header(case: str) -> dict[str, str]:
    text = (FAULTS / f"{case}.sh").read_text()
    fields = {}
    for key in ("desc", "source", "emulated"):
        m = re.search(rf"^# {key}: (.*(?:\n#   .*)*)", text, re.M)
        fields[key] = re.sub(r"\s*\n#\s+", " ", m.group(1)).strip() if m else ""
    url = re.search(r"https?://\S+", fields["source"])
    fields["url"] = url.group(0) if url else ""
    return fields


def build() -> dict:
    out = {}
    for case in cases():
        path = RAW / f"heldout-{case}.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        oracle = data["oracle"]
        truth_ok = "unparsed" not in oracle
        broken = [k for k, v in oracle.items() if k not in ("reasons", "values") and v != "pass"]
        per = {}
        for name in eval_matrix.CHECKER_LABELS:
            r = data["checkers"][name]
            h0 = json.loads((RAW / "H0.run1.json").read_text())[name]  # dev-set H0 noise
            verdict = score.outcome(case, broken, r, h0) if truth_ok else "no ground truth"
            per[name] = {"outcome": verdict, "flagged": r["flagged"],
                         "crashed": r["error"] is not None}  # fmt: skip
        if not truth_ok:
            broken = None
        out[case] = {**header(case), "broken_flows": broken,
                     "oracle_reasons": oracle.get("reasons", {}), "checkers": per}  # fmt: skip
    return out


def section(res: dict) -> str:
    labels = eval_matrix.CHECKER_LABELS
    breaking = [c for c, r in res.items() if r["broken_flows"]]
    no_truth = [c for c, r in res.items() if r["broken_flows"] is None]
    lines = [
        "## Held-out set",
        "",
        f"{len(res)} faults, one run each, in fresh `esimtm/full-24.04:d86c189` containers"
        " (`eval/eval_heldout.py`).",
        "",
        "**How they were chosen.** After the check code was frozen (git tag `checks-frozen`),",
        "by the same author who wrote esimtm, from public reports of real eSim toolchain",
        "failures (the URLs below), none already among F1-F15. Each report was turned into a",
        "Linux fault script in `eval/faults/heldout/`, whose header says how closely it",
        "follows the report. The culprit each checker must name was fixed in `eval/score.py`",
        "before the first run. This is weaker than faults written by someone who never saw",
        "esimtm, and is reported apart from the development set for that reason.",
        "",
        "| Fault | Report | Oracle breaks | " + " | ".join(labels.values()) + " |",
        "|---|---|---|" + "---|" * len(labels),
    ]
    for case, r in res.items():
        cells = [r["checkers"][n]["outcome"] + (" (crash)" if r["checkers"][n]["crashed"] else "")
                 for n in labels]  # fmt: skip
        lines.append(f"| {case}: {r['desc']} | {r['url']} | {'oracle could not run' if r['broken_flows'] is None else ', '.join(r['broken_flows']) or 'nothing'}"
                     " | " + " | ".join(cells) + " |")  # fmt: skip
    harmless = [c for c, r in res.items() if r["broken_flows"] == []]
    if harmless:
        lines += ["", f"{', '.join(harmless)} broke no oracle flow; they stay in the table, where"
                  " any flag counts as a false alarm."]  # fmt: skip
    if no_truth:
        lines += ["", f"{', '.join(no_truth)}: the oracle itself could not run (it needs a"
                  " temporary directory too), so there is no ground truth and the case is left out"
                  " of the totals. What each checker said is listed below."]  # fmt: skip
    lines += ["", f"Totals over the {len(breaking)} held-out faults that break a flow:", "",
              "| Checker | caught | vague | missed | false alarms |", "|---|---|---|---|---|"]  # fmt: skip
    for name, label in labels.items():
        t = {o: 0 for o in (*score.OUTCOMES, "no ground truth")}
        for r in res.values():
            t[r["checkers"][name]["outcome"]] += 1
        lines.append(f"| {label} | {t['caught']} of {len(breaking)} | {t['vague']} |"
                     f" {t['missed']} | {t['false alarm']} of {len(harmless)} |")  # fmt: skip
    lines += ["", "### What esimtm (full) and eSim's doctor said", ""]
    for case, r in res.items():
        for name in ("esimtm-deep", "B2", "B0"):
            said = "; ".join(f"{t}: {w[:160]}" for t, w in r["checkers"][name]["flagged"].items())
            lines.append(f"- **{case}, {labels[name]}** ({r['checkers'][name]['outcome']}):"
                         f" {said or 'nothing flagged'}")  # fmt: skip
    lines += ["", "### Sources", ""]
    lines += [f"- {case}: {r['source']} Emulation: {r['emulated']}" for case, r in res.items()]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if "--score-only" not in argv:
        for case in cases():
            start = time.monotonic()
            run(case)
            print(f"heldout {case}  {time.monotonic() - start:6.1f} s", flush=True)
    res = build()
    (HERE / "results" / "heldout.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n")
    dev = HERE / "results" / "dev.md"
    text = dev.read_text()
    text = text[: text.index("## Held-out set")] + section(res)
    dev.write_text(text)
    print(f"wrote {dev}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
