#!/usr/bin/env python3
# ruff: noqa: E501
"""ConfErr-style mutations of ~/.nghdl/config.ini (plan H4): an extra, mechanical fault set.

The mutations are generated from the real file of the full eSim 2.6 image, not
chosen by hand, using three ConfErr-style operator classes:

  key      for every key: delete it; misspell its name (drop the last letter);
           point its value at a path that does not exist
  section  for every section: delete it with its keys; misspell its header
  file     empty file; no file; a line without "=" (a parse error)

Each mutation runs once in a fresh esimtm/full-24.04 container: apply it, run
every checker (eval/eval_case.py), then the oracle (eval/oracle.sh, eSim's real
flows) as ground truth. Nothing here changes a checker.

Scoring, fixed before the first run:
  - A mutation "breaks" the flows the oracle fails (all pass on H0). If the
    oracle prints no verdict, the mutation is not scored.
  - A checker's flags minus its own H0 flags (its noise, eval/score.py) count.
  - Breaking mutation: "detected" if a remaining flag is on a tool that a
    broken flow needs (manifest [flows]); "detected, names the config" if that
    flag's reason also mentions config.ini or the mutated key or section;
    otherwise "missed". A crash is never a detection.
  - Mutation that breaks nothing: "false alarm" if any flag remains, else "quiet".
Added after the first run (eval/results/mutations-before-fix.md), with the fix it
prompted: esimtm also reports ~/.nghdl/config.ini problems, recorded as the flag
"nghdl-config" (eval/eval_case.py); it counts for nghdl and ngveri, the flows that
read the file directly. The "tools only" rows drop it, i.e. the rule above as first run.

    python3 eval/mutations.py run [ID ...]     # needs Docker and the images
    python3 eval/mutations.py score            # eval/results/mutations.md from saved runs
    python3 eval/mutations.py list
    python3 eval/mutations.py apply ID         # inside a container: mutate the file
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RAW = HERE / "results" / "raw"
OUT = HERE / "results" / "mutations.md"
IMAGE = "esimtm/full-24.04:d86c189"
REFS = Path(os.environ.get("ESIM_REFS", Path.home() / "refs" / "eSim"))
DEBCACHE = Path(os.environ.get("DEBCACHE", Path.home() / "esimtm-debcache"))
CHECKERS = {"B0": "B0 naive", "B1": "B1 2025 tool", "B2": "B2 eSim's doctor",
            "esimtm-status": "esimtm status", "esimtm-deep": "esimtm status --deep"}  # fmt: skip
FLOWS = ("simulation", "nghdl", "dcosim", "ngveri", "kicad", "gui")
CONFIG_FLAG = "nghdl-config"  # eval/eval_case.py
CONFIG_FLOWS = ("nghdl", "ngveri")
# extra rows: (label, checker, keep the config flag)
ROWS = [*((label, c, True) for c, label in CHECKERS.items()),
        ("esimtm status --deep, tools only", "esimtm-deep", False)]  # fmt: skip
BAD = "/nonexistent/esimtm-mutation"

# ~/.nghdl/config.ini exactly as eSim 2.6's installer writes it in the full image
ORIGINAL = """[NGHDL]
NGHDL_HOME = /home/esim/nghdl-simulator
DIGITAL_MODEL = %(NGHDL_HOME)s/src/xspice/icm
RELEASE = %(NGHDL_HOME)s/release
[SRC]
SRC_HOME = /home/esim/eSim/nghdl
LICENSE = %(SRC_HOME)s/LICENSE

[COSIM]
IVERILOG = /home/esim/nghdl-simulator/iverilog/bin/iverilog
VVP = /home/esim/nghdl-simulator/iverilog/bin/vvp
IVERILOG_LIB = /home/esim/nghdl-simulator/iverilog/lib
"""


def structure(text: str) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if m := re.fullmatch(r"\[(.+)\]", line.strip()):
            out.append((m.group(1), []))
        elif "=" in line and out:
            out[-1][1].append(line.split("=", 1)[0].strip())
    return out


def mutations() -> dict[str, tuple[str, str]]:
    """id -> (description, the thing mutated, for the 'names the config' rule)."""
    out: dict[str, tuple[str, str]] = {}
    for section, keys in structure(ORIGINAL):
        for key in keys:
            out[f"del-{key}"] = (f"[{section}] {key} deleted", key)
            out[f"typo-{key}"] = (f"[{section}] {key} misspelled as {key[:-1]}", key)
            out[f"badpath-{key}"] = (f"[{section}] {key} = {BAD}", key)
        out[f"del-section-{section}"] = (f"section [{section}] and its keys deleted", section)
        out[f"typo-section-{section}"] = (f"[{section}] misspelled as [{section[:-1]}]", section)
    out["file-empty"] = ("the file is empty", "config.ini")
    out["file-missing"] = ("the file does not exist", "config.ini")
    out["file-syntax"] = ('a line without "=" after [NGHDL] (configparser cannot parse it)',
                          "config.ini")  # fmt: skip
    return out


def mutate(text: str, mid: str) -> str | None:
    """The mutated file text, or None for no file."""
    lines = text.splitlines()
    kind, _, name = mid.partition("-")
    if mid == "file-empty":
        return ""
    if mid == "file-missing":
        return None
    if mid == "file-syntax":
        i = lines.index("[NGHDL]")
        return "\n".join(lines[: i + 1] + ["this line has no equals sign"] + lines[i + 1 :]) + "\n"
    if name.startswith("section-"):
        section = name[len("section-") :]
        i = lines.index(f"[{section}]")
        if kind == "typo":
            lines[i] = f"[{section[:-1]}]"
            return "\n".join(lines) + "\n"
        j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("[")), len(lines))
        return "\n".join(lines[:i] + lines[j:]) + "\n"
    i = next(k for k, ln in enumerate(lines) if ln.split("=", 1)[0].strip() == name and "=" in ln)
    if kind == "del":
        del lines[i]
    elif kind == "typo":
        lines[i] = f"{name[:-1]} =" + lines[i].split("=", 1)[1]
    elif kind == "badpath":
        lines[i] = f"{name} = {BAD}"
    return "\n".join(lines) + "\n"


SCRIPT = """
python3 /oracle/eval/mutations.py apply {mid} || {{ echo APPLY_FAILED; exit 3; }}
checkers=$(python3 /esimtm/eval/eval_case.py)
oracle=$(bash /oracle/eval/oracle.sh 2>/dev/null) || true
python3 -c 'import json,sys; print(json.dumps({{"checkers": json.loads(sys.argv[1]),
  "oracle": json.loads(sys.argv[2]) if sys.argv[2].startswith("{{") else {{"unparsed": sys.argv[2][-300:]}}}}))' "$checkers" "$oracle"
"""


def run_one(mid: str) -> str:
    argv = ["docker", "run", "--rm", "-u", "esim", "-v", f"{REPO}:/esimtm:ro",
            "-v", f"{REFS}:/oracle/eSim:ro", "-v", f"{HERE}:/oracle/eval:ro",
            "-v", f"{DEBCACHE}:/oracle/debs:ro", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-e", "ESIMTM_HOME=/home/esim/.esim-tm", IMAGE, "bash", "-c", SCRIPT.format(mid=mid)]  # fmt: skip
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=1500)
    if proc.returncode != 0 or not proc.stdout.strip():
        return f"{mid}: FAILED rc {proc.returncode} {proc.stdout[-200:]} {proc.stderr[-200:]}"
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"mut-{mid}.json").write_text(proc.stdout.strip().splitlines()[-1] + "\n")
    return f"{mid}: ok"


def verdict(result: dict, noise: dict, broken: list[str], needs: dict, token: str) -> str:
    if result.get("error"):
        flagged = {}
    else:
        clean = {} if noise.get("error") else noise.get("flagged", {})
        flagged = {t: r for t, r in result.get("flagged", {}).items() if clean.get(t) != r}
    if not broken:
        return "false alarm" if flagged else "quiet"
    relevant = {t: r for t, r in flagged.items() if any(t in needs[f] for f in broken)}
    if not relevant:
        return "missed"
    named = any("config.ini" in r or token in r for r in relevant.values())
    return "detected, names the config" if named else "detected"


def score() -> None:
    sys.path.insert(0, str(REPO / "src"))
    from esimtm.flows import flow_tools
    from esimtm.manifest import load_manifest

    needs = {f: (*flow_tools(e), CONFIG_FLAG) if f in CONFIG_FLOWS else flow_tools(e)
             for f, e in load_manifest().flows.items()}  # fmt: skip
    h0 = json.loads((RAW / "H0.run1.json").read_text())
    rows, tally = [], {label: {} for label, _, _ in ROWS}
    scored = breaking = 0
    for mid, (desc, token) in mutations().items():
        path = RAW / f"mut-{mid}.json"
        if not path.exists():
            rows.append(f"| {mid} | {desc} | not run |" + " |" * len(ROWS))
            continue
        doc = json.loads(path.read_text())
        oracle = doc["oracle"]
        if "unparsed" in oracle:
            rows.append(f"| {mid} | {desc} | no verdict (not scored) |" + " |" * len(ROWS))
            continue
        scored += 1
        broken = [f for f in FLOWS if oracle.get(f) != "pass"]
        breaking += bool(broken)
        cells = []
        for label, c, keep in ROWS:
            result = dict(doc["checkers"][c])
            if not keep:
                result["flagged"] = {t: r for t, r in result.get("flagged", {}).items()
                                     if t != CONFIG_FLAG}  # fmt: skip
            v = verdict(result, h0[c], broken, needs, token)
            tally[label][v] = tally[label].get(v, 0) + 1
            cells.append(v)
        rows.append(
            f"| {mid} | {desc} | {', '.join(broken) or 'nothing'} | " + " | ".join(cells) + " |"
        )
    harmless = scored - breaking
    lines = [
        "# ConfErr-style mutations of ~/.nghdl/config.ini (plan H4)",
        "",
        "Written by `eval/mutations.py score` from `eval/results/raw/mut-*.json`. Each mutation",
        "ran once in a fresh esimtm/full-24.04 container; the oracle (eSim's real flows) is the",
        "ground truth. The mutations are generated from the file, not picked; the scoring rule",
        "is in the script's docstring and was fixed before the first run.",
        "",
        f"{len(mutations())} mutations; {scored} with an oracle verdict: {breaking} break at least",
        f"one flow, {harmless} break nothing.",
        "",
        f"| Checker | detected (of {breaking}) | of which names the config | missed | false alarms (of {harmless}) |",
        "|---|---|---|---|---|",
    ]
    for label, _, _ in ROWS:
        t = tally[label]
        det = t.get("detected", 0) + t.get("detected, names the config", 0)
        lines.append(f"| {label} | {det} | {t.get('detected, names the config', 0)} |"
                     f" {t.get('missed', 0)} | {t.get('false alarm', 0)} |")  # fmt: skip
    lines += ["", "## Per mutation", "",
              "| Mutation | What | Oracle: broken flows | " + " | ".join(r[0] for r in ROWS) + " |",
              "|---|---|---|" + "---|" * len(ROWS)]  # fmt: skip
    OUT.write_text("\n".join(lines + rows) + "\n")
    print(f"wrote {OUT}")


def main(argv: list[str]) -> int:
    cmd, rest = (argv[0], argv[1:]) if argv else ("list", [])
    if cmd == "list":
        for mid, (desc, _) in mutations().items():
            print(f"{mid:28} {desc}")
    elif cmd == "apply":
        path = Path.home() / ".nghdl" / "config.ini"
        new = mutate(path.read_text(), rest[0])
        if new is None:
            path.unlink()
        else:
            path.write_text(new)
    elif cmd == "run":
        ids = rest or list(mutations())
        with ThreadPoolExecutor(max_workers=int(os.environ.get("JOBS", "3"))) as pool:
            for line in pool.map(run_one, ids):
                print(line, flush=True)
        score()
    elif cmd == "score":
        score()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
