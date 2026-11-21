#!/usr/bin/env python3
"""Run the real esimtm CLI in the reference containers and save its text output.

For the design document: `esimtm status` and `esimtm doctor`, exactly as a
user would see them in a 100-column terminal, in fresh containers of
empty-24.04, analog-24.04 and full-24.04, and full-24.04 with eval faults F3
(mcode GHDL) and F13 (QtSvg missing). Output goes to docs/demo/<case>.<command>.txt,
with the exit code appended on a final line.

    python3 eval/demo.py [CASE ...]        # or: make demo
Same container setup as eval/gate3.py (python3 is installed in the empty
images first; the repo is mounted read-only).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "eval"))
import gate3  # noqa: E402

OUT = REPO / "docs" / "demo"
CASES = {
    "empty-24.04": {"image": "empty-24.04"},
    "analog-24.04": {"image": "analog-24.04"},
    "full-24.04": {"image": "full-24.04"},
    "F3": {"image": "full-24.04", "fault": "F3"},
    "F13": {"image": "full-24.04", "fault": "F13"},
}
COMMANDS = ("status", "doctor")
MARK = "=== esimtm {cmd} ==="


def run(case: str, spec: dict, timeout: int = 900) -> dict[str, tuple[int, str]]:
    """{command: (exit code, text output)} for one fresh container."""
    steps = [gate3.INSTALL_PYTHON]
    mounts = ["-v", f"{REPO}:/esimtm:ro"]
    if spec.get("fault"):
        mounts += ["-v", f"{gate3.DEBCACHE}:/oracle/debs:ro"]
        steps.append(f"bash /esimtm/eval/faults/{spec['fault']}.sh > /tmp/apply.log 2>&1")
    for cmd in COMMANDS:
        steps.append(f"echo '{MARK.format(cmd=cmd)}'; python3 -m esimtm {cmd}; echo \"exit=$?\"")
    env = ["-e", "PYTHONPATH=/esimtm/src", "-e", "PYTHONDONTWRITEBYTECODE=1",
           "-e", "COLUMNS=100", "-e", "ESIMTM_HOME=/tmp/esimtm"]  # fmt: skip
    image = f"esimtm/{spec['image']}:{gate3.TAG}"
    proc = subprocess.run(
        ["docker", "run", "--rm", *mounts, *env, image, "bash", "-c", "\n".join(steps)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{case}: container failed rc={proc.returncode}: {proc.stderr[-800:]}")
    found: dict[str, tuple[int, str]] = {}
    chunks = proc.stdout.split("=== esimtm ")[1:]
    for chunk in chunks:
        cmd, _, body = chunk.partition(" ===\n")
        text, _, code = body.rpartition("exit=")
        found[cmd] = (int(code.strip()), text)
    return found


def main(argv: list[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for case in argv or list(CASES):
        for cmd, (code, text) in run(case, CASES[case]).items():
            path = OUT / f"{case}.{cmd}.txt"
            path.write_text(f"$ esimtm {cmd}\n{text}[exit code {code}]\n", encoding="utf-8")
            print(f"{case:14} {cmd:7} exit {code}  -> {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
