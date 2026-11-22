#!/usr/bin/env python3
"""esimtm check-updates and update on real machines (two fresh full-24.04 containers).

    python3 eval/updates_real.py > docs/demo/updates.txt

ghdl-old:  GHDL taken back to noble's 4.1.0+dfsg-0ubuntu2, so noble-updates'
           0ubuntu2.1 is a real update within the tested maximum. Runs
           check-updates, update --dry-run, a real update --yes, then status
           and check-updates again.
kicad10:   KiCad's 10.0 PPA added next to the 9.0 one (eval F7's KiCad 10). Runs
           check-updates, update --yes (must hold KiCad 10 back) and
           update --allow-untested --dry-run.
Both need network (apt). Uses the reference images (docker/README.md).
"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import capture_fixtures  # noqa: E402
import gate3  # noqa: E402

RUN = 'run() { echo "=== esimtm $* ==="; python3 -m esimtm "$@"; echo "exit=$?"; }'
CASES = {
    "ghdl-old": [
        capture_fixtures.GHDL_OLD,
        "dpkg-query -W ghdl-llvm ghdl-gcc ghdl-common",
        "run check-updates",
        "run update --dry-run",
        "run update --yes",
        "dpkg-query -W ghdl-llvm ghdl-gcc ghdl-common",
        "run status",
        "run check-updates",
    ],
    "kicad10": [
        capture_fixtures.VARIANTS["full-24.04+kicad10-ppa"]["setup"],
        "run check-updates",
        "run update --yes",
        "run update --allow-untested --dry-run",
        "dpkg-query -W kicad",
    ],
}


def main() -> int:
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
    for case, steps in CASES.items():
        script = "\n".join([gate3.INSTALL_PYTHON, RUN, *steps])
        proc = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{gate3.REPO}:/esimtm:ro",
                *env,
                f"esimtm/full-24.04:{gate3.TAG}",
                "bash",
                "-c",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=1800,
        )
        if proc.returncode != 0:
            sys.exit(f"{case}: container failed rc={proc.returncode}: {proc.stderr[-2000:]}")
        print(f"##### {case}")
        print(proc.stdout, end="")
        print("--- stderr")
        print(proc.stderr, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
