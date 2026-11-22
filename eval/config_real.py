#!/usr/bin/env python3
"""esimtm config on a real machine: eval F8 in a fresh full-24.04 container.

    python3 eval/config_real.py > docs/demo/config-F8.txt

Applies fault F8 (NGHDL_HOME deleted, apt ngspice installed), then runs
config show, apply, rollback; checks the rollback is byte-identical with
cmp; then makes the file root-owned and runs apply as the user and as root
(both must refuse, exit 4). Needs the reference images (docker/README.md).
"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate3  # noqa: E402

steps = [
    gate3.INSTALL_PYTHON,
    "bash /esimtm/eval/faults/F8.sh > /tmp/apply.log 2>&1 || { cat /tmp/apply.log; exit 1; }",
    "cp ~/.nghdl/config.ini /tmp/f8.ini; sha256sum ~/.nghdl/config.ini ~/.esim/config.ini",
    'run() { echo "=== esimtm $* ==="; python3 -m esimtm "$@"; echo "exit=$?"; }',
    "run config show",
    "run status",
    "run config apply --dry-run",
    "run config apply --yes",
    "cat ~/.nghdl/config.ini",
    "run status",
    "run config rollback --list",
    "run config rollback --yes",
    "cmp ~/.nghdl/config.ini /tmp/f8.ini && echo BYTE-IDENTICAL",
    "sha256sum ~/.nghdl/config.ini ~/.esim/config.ini",
    "echo '--- root-owned file from an old sudo run'; sudo chown root:root ~/.nghdl/config.ini",
    "run config show | tail -4",
    "run config apply --yes",
    'sudo chown "$(id -un):" ~/.nghdl/config.ini',
    "echo '--- as root'; sudo -E env PYTHONPATH=/esimtm/src python3 -m esimtm config apply --yes",
    'echo "exit=$?"',
    "run log --tail 6",
]
env = [
    "-e",
    "PYTHONPATH=/esimtm/src",
    "-e",
    "PYTHONDONTWRITEBYTECODE=1",
    "-e",
    "COLUMNS=100",
    "-e",
    "ESIMTM_HOME=/tmp/esimtm",
]
proc = subprocess.run(
    [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{gate3.REPO}:/esimtm:ro",
        "-v",
        f"{gate3.DEBCACHE}:/oracle/debs:ro",
        *env,
        f"esimtm/full-24.04:{gate3.TAG}",
        "bash",
        "-c",
        "\n".join(steps),
    ],
    capture_output=True,
    text=True,
    timeout=900,
)
if proc.returncode != 0:
    sys.exit(f"container failed rc={proc.returncode}: {proc.stderr[-2000:]}")
print(proc.stdout, end="")
print("--- stderr")
print(proc.stderr, end="")
