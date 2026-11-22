"""B1: the 2025 intern tool's detection rules, re-implemented. AN APPROXIMATION.

Source: github.com/Autumn-21/eSim-Tool-Manager at
3e3da948a48048b28e9d862111933f205b45b7f9, directory Ubuntu-Standalone/.
That tool is a PyQt5 GUI; we cannot run it headless, so its detection rules
are re-implemented here, rule by rule:

  ngspice   live: `which ngspice`; missing -> "not installed"
            (ngspice_package_manager.py:34-41, :43-60)
  kicad     live: `which kicad` and `dpkg -s kicad` Version; missing -> not
            installed (kicad_package_manager.py:77-99). No version limit.
  ghdl, verilator
            no live check: the status shown is the "installed" field of
            install_details.json, written once at install time
            (ghdl_package_manager.py:189-196, verilator_package_manager.py:10-30).
            We assume the record says "Yes" (the tool was installed, then the
            fault happened), so these are never flagged. This is the
            stored-state behaviour the plan calls the 2025 tool's
            version-drift bug.
  python    checks pip packages from its own list (pyqt5, ...) in its own
            venv (python_packages_manager.py:77-100); it has no PyQt6 /
            eSim-venv check, so python-pyqt6 is never flagged.
  iverilog, make, gcc
            not managed by the tool at all: never flagged.

Approximation notes: the tool also never compares versions with a minimum,
so nothing is flagged for being too old.
"""

from __future__ import annotations

import shutil
import subprocess


def detect(manifest=None, release=None) -> dict[str, str]:
    flagged = {}
    if not shutil.which("ngspice"):  # ngspice_package_manager.py:36
        flagged["ngspice-nghdl"] = "ngspice: the package is not installed (which ngspice)"
    kicad = shutil.which("kicad")  # kicad_package_manager.py:81
    version = ""
    if kicad:
        try:  # kicad_package_manager.py:82-84
            out = subprocess.run(["dpkg", "-s", "kicad"], capture_output=True, text=True,
                                 timeout=20).stdout  # fmt: skip
            version = next((ln.split(":", 1)[1].strip() for ln in out.splitlines()
                            if ln.startswith("Version")), "")  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            version = ""
    if not kicad or not version:  # the CalledProcessError branch, :93-99
        flagged["kicad"] = "KiCad: Not Installed"
    return flagged
