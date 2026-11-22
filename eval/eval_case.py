#!/usr/bin/env python3
"""Run every checker and ablation once on the machine it runs on; print one JSON object.

Started inside a fresh reference container by eval/eval_matrix.py, after the
eval fault was applied. Each checker reports {tool: reason} for what it
flags, or an error (a crash never counts as a detection), and its time.

  B0, B1, B2           eval/baselines (B2 runs eSim's own `esim --doctor`)
  esimtm-deep          `esimtm status --deep`: the full system
  esimtm-status        `esimtm status`: without the use-emulating checks
  deep-no-gaps         full system, classifier gap rules G1-G7 off
  status-no-gaps       no checks and no gap rules
  deep-no-provenance   full system, package/provenance checks off
  deep-with-adapter    full system with eSim's doctor run through the adapter
"""

from __future__ import annotations

import contextlib
import json
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE)]

import ablations  # noqa: E402
from baselines import b0, b1, b2  # noqa: E402

from esimtm import cli  # noqa: E402
from esimtm.manifest import load_manifest  # noqa: E402

CONFIG_FLAG = "nghdl-config"


def esimtm_run(deep: bool, ablation=contextlib.nullcontext, doctor: bool = False):
    def run(manifest, release):
        with ablation():
            host = cli.Host.real()
            snap = cli.take_snapshot(manifest, host, with_doctor=doctor)
            if deep:
                cli.run_deep_checks(snap, host)
        # the reason a user sees, with the other findings esimtm keeps next to it
        flagged = {
            t: s.reason + "".join(f" | also {v.state.name}: {v.reason}" for v in s.also)
            for t, s in snap.states.items()
            if not s.state.healthy
        }
        # ~/.nghdl/config.ini problems that block a flow (status shows them per flow).
        # Not a tool: eval/score.py treats it as any other flag (never the culprit), and
        # eval/mutations.py counts it for the flows that read the file (nghdl, ngveri).
        if snap.config_problems:
            flagged[CONFIG_FLAG] = " | ".join(f.message for f in snap.config_problems)
        # esimtm's own per-flow verdict (plan C4), scored per flow by eval_matrix.py
        blocked = [f.name for f in cli._flows(snap) if not f.ready]
        return flagged, blocked

    return run


CHECKERS = {
    "B0": b0.detect,
    "B1": b1.detect,
    "B2": b2.detect,
    "esimtm-deep": esimtm_run(True),
    "esimtm-status": esimtm_run(False),
    "deep-no-gaps": esimtm_run(True, ablations.no_gap_rules),
    "status-no-gaps": esimtm_run(False, ablations.no_gap_rules),
    "deep-no-provenance": esimtm_run(True, ablations.no_provenance),
    "deep-with-adapter": esimtm_run(True, doctor=True),
}


def main() -> int:
    from esimtm.platform import detect

    manifest = load_manifest()
    plat = detect()
    release = plat.os.version_id if plat.os else None
    out = {}
    for name, fn in CHECKERS.items():
        start = time.monotonic()
        blocked = None
        try:
            flagged, error = fn(manifest, release), None
            if isinstance(flagged, tuple):  # esimtm: (flags, the flows it calls not ready)
                flagged, blocked = flagged
        except Exception as exc:  # a crash is recorded, never counted as a detection
            flagged, error = {}, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-600:]}"
        out[name] = {"flagged": flagged, "error": error, "flows_blocked": blocked,
                     "seconds": round(time.monotonic() - start, 2)}  # fmt: skip
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
