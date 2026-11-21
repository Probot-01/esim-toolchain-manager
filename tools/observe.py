#!/usr/bin/env python3
"""Observe this machine and print every tool's state as JSON (a developer tool, not the CLI).

Runs the whole Phase 3 pipeline on the machine it is started on: platform
detection, the eSim locator, the probes, eSim's own doctor (through the
adapter, when an eSim tree is found) and the classifier. Gate 3 runs it
inside the reference containers (eval/gate3.py).

    python3 tools/observe.py [--version-stub] [--no-doctor] [--no-smoke]

--version-stub  read/compare versions with tests/version_stub.py while
                esimtm.versions is unwritten (D4). Ignored once it works.
Stdlib only; needs Python >= 3.11 and esimtm importable (it adds ../src).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from esimtm import classifier  # noqa: E402
from esimtm.doctor_adapter import run_doctor  # noqa: E402
from esimtm.esim_locator import locate  # noqa: E402
from esimtm.manifest import load_manifest  # noqa: E402
from esimtm.platform import detect  # noqa: E402
from esimtm.probes import probe_all  # noqa: E402


def observe(use_stub: bool, doctor: bool = True, smoke: bool = True) -> dict:
    stubbed = False
    if use_stub:
        sys.path.insert(0, str(REPO / "tests"))
        import version_stub

        stubbed = version_stub.install(classifier)
    manifest = load_manifest()
    plat = detect()
    loc = locate(expected_version=manifest.esim.version)
    obs = probe_all(manifest, location=loc, smoke=smoke)
    adapter = run_doctor(loc.tree) if doctor else None
    states = classifier.classify(
        manifest,
        obs,
        adapter.findings if adapter else None,
        plat.os.version_id if plat.os else None,
    )
    return {
        "release": plat.os.version_id if plat.os else None,
        "version_stub": stubbed,
        "esim": {
            "status": loc.status.value,
            "tree": loc.tree,
            "version": loc.active.version if loc.active else None,
            "issues": [f.issue.value for f in loc.findings],
        },
        "doctor": {
            "available": adapter.available if adapter else False,
            "reason": adapter.reason if adapter else "not run",
            "failed": [f.key for f in adapter.findings if not f.ok] if adapter else [],
        },
        "tools": {
            name: {
                "state": s.state.name,
                "reason": s.reason,
                "also": [v.state.name for v in s.also],
                "path": s.evidence.path,
                "version": s.evidence.version,
                "package": s.evidence.package,
                "doctor_ok": s.doctor_ok,
            }
            for name, s in states.items()
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version-stub", action="store_true")
    ap.add_argument("--no-doctor", action="store_true")
    ap.add_argument("--no-smoke", action="store_true")
    args = ap.parse_args(argv)
    result = observe(args.version_stub, not args.no_doctor, not args.no_smoke)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
