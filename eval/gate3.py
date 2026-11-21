#!/usr/bin/env python3
"""Gate 3: run the real probes inside the reference containers and check every tool's state.

For each case in tests/data/gate3_expected.json, start a fresh container of
its image (docker run --rm), apply the eval fault if the case has one, then
run tools/observe.py there, with the repo mounted read-only at /esimtm. The
observed state of each tool is compared with the hand-written expectation.

Python in the container: esimtm needs Python >= 3.11. full-24.04 and
analog-24.04 have the system python3 (3.12). The empty images have none,
so the case installs Ubuntu's python3 with apt first (needs network). That
adds only /usr/bin/python3 and its stdlib, which no probe looks at (the
python-pyqt6 probe checks eSim's venv, ~/.esim/env).

Results go to eval/gate3/results.json and results.md, with eSim's own doctor
verdict next to ours: live (the adapter runs ToolchainCheck in the same
container) and from the Phase 1 report in eval/doctor/<fault>.txt.

    python3 eval/gate3.py [CASE ...]        # all cases by default; exit 1 on a mismatch
Needs Docker, the images (docker/README.md) and the deb cache for faults
(eval/README.md, default ~/esimtm-debcache).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EXPECTED = REPO / "tests" / "data" / "gate3_expected.json"
OUT = REPO / "eval" / "gate3"
TAG = "d86c189"
DEBCACHE = Path(os.environ.get("DEBCACHE", Path.home() / "esimtm-debcache"))
sys.path.insert(0, str(REPO / "src"))

from esimtm.doctor_adapter import parse_report  # noqa: E402

INSTALL_PYTHON = (
    "command -v python3 >/dev/null || { sudo apt-get update -qq >/dev/null"
    " && sudo apt-get install -y -qq --no-install-recommends python3 >/dev/null; }"
)


def load_expected() -> dict:
    return json.loads(EXPECTED.read_text())["cases"]


def run_case(name: str, spec: dict, timeout: int = 900) -> dict:
    steps = [INSTALL_PYTHON]
    mounts = ["-v", f"{REPO}:/esimtm:ro"]
    if spec.get("fault"):
        mounts += ["-v", f"{DEBCACHE}:/oracle/debs:ro"]
        steps.append(f"bash /esimtm/eval/faults/{spec['fault']}.sh > /tmp/apply.log 2>&1")
    steps.append("python3 /esimtm/tools/observe.py --version-stub")
    script = "set -e\n" + "\n".join(steps)
    started = time.monotonic()
    image = f"esimtm/{spec['image']}:{TAG}"
    argv = ["docker", "run", "--rm", *mounts, "-e", "PYTHONDONTWRITEBYTECODE=1", image]
    proc = subprocess.run(
        [*argv, "bash", "-c", script],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{name}: container failed rc={proc.returncode}: {proc.stderr[-800:]}")
    result = json.loads(proc.stdout)
    result["seconds"] = round(time.monotonic() - started, 1)
    return result


def expected_state(spec: dict, tool: str) -> tuple[str, list[str] | None]:
    entry = spec["tools"].get(tool)
    if entry is None:
        return spec["default"], None
    return entry["state"], entry.get("also")


def mismatches(name: str, spec: dict, observed: dict) -> list[str]:
    out = []
    for tool, got in observed["tools"].items():
        want, also = expected_state(spec, tool)
        if got["state"] != want:
            out.append(f"{name}/{tool}: expected {want}, got {got['state']} ({got['reason']})")
        elif also is not None and got["also"] != also:
            out.append(f"{name}/{tool}: expected also={also}, got also={got['also']}")
    return out


def saved_doctor(fault: str | None) -> str:
    """The Phase 1 doctor verdict for this fault, from eval/doctor/<fault>.txt."""
    if not fault:
        return ""
    text = (REPO / "eval" / "doctor" / f"{fault}.txt").read_text()
    bad = [f.key for f in parse_report(text) if not f.ok]
    return "all OK" if not bad else "MISSING: " + ", ".join(bad)


def write_report(results: dict[str, dict], expected: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    lines = [
        "# Gate 3 results",
        "",
        "Written by `eval/gate3.py` (`make gate3`). Each case ran in a fresh",
        f"`esimtm/<image>:{TAG}` container; states come from `tools/observe.py`",
        "running there. Expected states: `tests/data/gate3_expected.json`.",
        "",
        "## Expected vs actual, every tool",
        "",
        "| Case | Tool | Expected | Actual | also | Match |",
        "|---|---|---|---|---|---|",
    ]
    for name, res in results.items():
        spec = expected[name]
        for tool, got in res["tools"].items():
            want, _ = expected_state(spec, tool)
            ok = "yes" if not mismatches(name, spec, {"tools": {tool: got}}) else "**NO**"
            also = ", ".join(got["also"]) or ""
            lines.append(f"| {name} | {tool} | {want} | {got['state']} | {also} | {ok} |")
    lines += [
        "",
        "## Faults: esimtm vs eSim's doctor",
        "",
        "Doctor (live) is ToolchainCheck run by the adapter in the same container,",
        "per tool. Doctor (Phase 1) is the saved `esim --doctor` report for the fault.",
        "",
        "| Fault | Tool | esimtm | Doctor (live) | Doctor (Phase 1 report) | Reason (esimtm) |",
        "|---|---|---|---|---|---|",
    ]
    for name, res in results.items():
        fault = expected[name].get("fault")
        if not fault:
            continue
        for tool, got in res["tools"].items():
            if got["state"] == "OK":
                continue
            live = {True: "OK", False: "flags it", None: "no check"}[got["doctor_ok"]]
            reason = got["reason"].replace("|", "\\|")
            lines.append(
                f"| {fault} | {tool} | {got['state']} | {live} | {saved_doctor(fault)} | {reason} |"
            )
    lines.append("")
    (OUT / "results.md").write_text("\n".join(lines))


def main(argv: list[str]) -> int:
    expected = load_expected()
    names = argv or list(expected)
    results, problems = {}, []
    for name in names:
        res = run_case(name, expected[name])
        results[name] = res
        bad = mismatches(name, expected[name], res)
        problems += bad
        print(f"{name:14} {res['seconds']:6.1f}s  {'ok' if not bad else 'MISMATCH'}", flush=True)
    write_report(results, expected)
    for p in problems:
        print("  " + p)
    print(f"report: {OUT.relative_to(REPO)}/results.md")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
