"""B2: eSim's own doctor, `esim --doctor` (src/maker/ToolchainCheck.py), run as eSim ships it.

The report is parsed with esimtm.doctor_adapter.parse_report, and each failed
check is mapped to a manifest tool with the classifier's DOCTOR_KEYS. The
reason is the doctor's own path, detail and fix text, so its cause can be
judged (eval F8: the fix it prints is "reinstall the eSim simulator build").
"""

from __future__ import annotations

import subprocess

from esimtm.classifier import DOCTOR_KEYS
from esimtm.doctor_adapter import parse_report


def detect(manifest=None, release=None) -> dict[str, str]:
    proc = subprocess.run(["esim", "--doctor"], capture_output=True, text=True, timeout=120)
    findings = parse_report(proc.stdout)
    if not findings:
        raise RuntimeError(f"esim --doctor gave no report (rc {proc.returncode})")
    flagged: dict[str, str] = {}
    for f in findings:
        if f.ok:
            continue
        tool = DOCTOR_KEYS.get(f.key)
        if tool:
            text = f"[{f.key}] {f.label}: {f.path}. fix: {f.hint}"
            flagged[tool] = (flagged[tool] + " | " + text) if tool in flagged else text
    return flagged
