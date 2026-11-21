#!/usr/bin/env python3
"""Headless NgVeri (Verilator) model build, step for step what eSim's NgVeri does.

Called by eval/oracle.sh with eSim's venv python. It does NOT import esimtm.
It drives eSim's own maker.ModelGeneration through the sequence in
src/maker/NgVeri.py at the pinned commit:
  GUI thread:  resolve_identity, verilogfile, verilogParse, getPortInfo, cfuncmod,
               ifspecwrite, sim_main_header, sim_main, modpathlst
  worker:      run_verilator, make_verilator, copy_verilator, runMake, runMakeInstall
(_legacy_build_pipeline). It skips require_legacy_toolchain(), because that
calls eSim's own doctor, and the oracle must not depend on the doctor. It also
skips the Makerchip ToS dialog, the source snapshot and the backend-switch
prompt, none of which affect the build.

Usage: oracle_ngveri.py <eSim_HOME> <verilog file>
Prints "STEP <name> ok|fail" and exits non-zero on the first failure.
"""

import os
import shutil
import sys
import tempfile


def main():
    esim_home, src = sys.argv[1], os.path.abspath(sys.argv[2])
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, os.path.join(esim_home, "src"))
    # verilogfile() copies the source into the model dir. Give it a private copy.
    work = tempfile.mkdtemp(prefix="ngveri-oracle-")
    local = os.path.join(work, os.path.basename(src))
    shutil.copy(src, local)
    try:
        from PyQt6 import QtWidgets

        app = QtWidgets.QApplication([])  # noqa: F841 - QTextEdit needs an app
        from maker import ModelGeneration
    except Exception as exc:  # noqa: BLE001
        print(f"STEP import fail ({exc.__class__.__name__}: {exc})", flush=True)
        sys.exit(1)
    print("STEP import ok", flush=True)

    term = QtWidgets.QTextEdit()
    model = ModelGeneration.ModelGeneration(local, term)

    def check(name, result):
        ok = result not in ("Error", False)
        print(f"STEP {name} {'ok' if ok else 'fail'}", flush=True)
        if not ok:
            log = term.toPlainText().strip().splitlines()
            sys.stderr.write("\n".join(log[-12:]) + "\n")
            sys.exit(1)

    check("resolve_identity", model.resolve_identity())
    check("verilogfile", model.verilogfile())
    check("verilogParse", model.verilogParse())
    for name in (
        "getPortInfo",
        "cfuncmod",
        "ifspecwrite",
        "sim_main_header",
        "sim_main",
        "modpathlst",
    ):
        try:
            getattr(model, name)()
        except Exception as exc:  # noqa: BLE001
            print(f"STEP {name} fail ({exc})", flush=True)
            sys.exit(1)
        print(f"STEP {name} ok", flush=True)
    for name in ("run_verilator", "make_verilator", "copy_verilator", "runMake", "runMakeInstall"):
        check(name, getattr(model, name)())


if __name__ == "__main__":
    main()
