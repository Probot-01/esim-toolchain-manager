#!/usr/bin/env python3
"""Headless NGHDL model build, step for step what eSim's NGHDL GUI does.

Called by eval/oracle.sh. It does NOT import esimtm. It imports only eSim's
own NGHDL modules, from the SRC_HOME that ~/.nghdl/config.ini records.

Steps, mirroring nghdl/src/ngspice_ghdl.py at the pinned eSim commit:
  createModelDirectory  -> mkdir <DIGITAL_MODEL>/ghdl/<model>
  addingModelInModpath  -> model_teardown._append_modpath_line(modpath.lst)
  createModelFiles      -> ModelGeneration(...).readPortInfo/createCfuncModFile/
                           createIfSpecFile/createTestbench/createServerScript/
                           createSockScript, move the files into place,
                           copy the ghdlserver sources, `bash compile.sh`
  runMake               -> `make` in <RELEASE>/src/xspice/icm
  runMakeInstall        -> `make install` in the same dir
Then, the same commands start_server.sh runs (ghdl -i/-a/-e -Wl,ghdlserver.o),
done here in a scratch copy of DUTghdl so a failure is attributed to GHDL.

Usage: oracle_nghdl.py <vhdl file> <workdir>
Prints one line per step: "STEP <name> rc=<n>", and exits non-zero on the
first failure. The last lines of a failing command's output go to stderr.
"""

import os
import shutil
import subprocess
import sys
from configparser import ConfigParser


def step(name, cmd, cwd, timeout=900):
    try:
        res = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=timeout
        )
        rc, out = res.returncode, res.stdout + res.stderr
    except (OSError, subprocess.SubprocessError) as exc:
        rc, out = 127, str(exc)
    print(f"STEP {name} rc={rc}", flush=True)
    if rc != 0:
        sys.stderr.write("\n".join(out.strip().splitlines()[-8:]) + "\n")
        sys.exit(1)


def main():
    vhdl, work = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    home = os.path.expanduser("~")
    parser = ConfigParser()
    parser.read(os.path.join(home, ".nghdl", "config.ini"))
    try:
        src_home = parser.get("SRC", "SRC_HOME")
        digital = os.path.join(parser.get("NGHDL", "DIGITAL_MODEL"), "ghdl")
        release = parser.get("NGHDL", "RELEASE")
    except Exception as exc:  # noqa: BLE001 - report any config problem as a step failure
        print("STEP config rc=1", flush=True)
        sys.stderr.write(f"~/.nghdl/config.ini unusable: {exc}\n")
        sys.exit(1)
    print("STEP config rc=0", flush=True)

    sys.path.insert(0, os.path.join(src_home, "src"))
    try:
        import model_teardown
        from model_generation import ModelGeneration
    except Exception as exc:  # noqa: BLE001
        print("STEP import-nghdl rc=1", flush=True)
        sys.stderr.write(f"cannot import nghdl sources from {src_home}: {exc}\n")
        sys.exit(1)
    print("STEP import-nghdl rc=0", flush=True)

    name = os.path.splitext(os.path.basename(vhdl))[0]
    path = os.path.join(digital, name)
    dut = os.path.join(path, "DUTghdl")
    os.makedirs(path, exist_ok=True)  # createModelDirectory
    model_teardown._append_modpath_line(os.path.join(digital, "modpath.lst"), name)

    gen = os.path.join(work, "gen")
    os.makedirs(gen, exist_ok=True)
    model = ModelGeneration(vhdl, outdir=gen)  # createModelFiles
    model.readPortInfo()
    model.createCfuncModFile()
    model.createIfSpecFile()
    model.createTestbench()
    model.createServerScript()
    model.createSockScript()
    shutil.move(os.path.join(gen, "cfunc.mod"), os.path.join(path, "cfunc.mod"))
    shutil.move(os.path.join(gen, "ifspec.ifs"), os.path.join(path, "ifspec.ifs"))
    os.makedirs(dut, exist_ok=True)
    for f in ("connection_info.txt", "start_server.sh", "sock_pkg_create.sh", name + "_tb.vhdl"):
        shutil.move(os.path.join(gen, f), os.path.join(dut, f))
    shutil.copy(vhdl, dut)
    ghdlsrc = os.path.join(src_home, "src", "ghdlserver")
    for f in (
        "compile.sh",
        "uthash.h",
        "ghdlserver.c",
        "ghdlserver.h",
        "Utility_Package.vhdl",
        "Vhpi_Package.vhdl",
    ):
        shutil.copy(os.path.join(ghdlsrc, f), dut)
    print("STEP generate rc=0", flush=True)
    step("compile-ghdlserver", ["bash", "compile.sh"], dut)  # gcc -c ghdlserver.c
    os.chmod(os.path.join(dut, "start_server.sh"), 0o775)
    os.chmod(os.path.join(dut, "sock_pkg_create.sh"), 0o775)

    # The GHDL commands start_server.sh runs, in a scratch copy of DUTghdl.
    scratch = os.path.join(work, "ghdl-check")
    shutil.copytree(dut, scratch)
    step("sock_pkg", ["./sock_pkg_create.sh", "5000", "127.0.0.1"], scratch)
    for vhd in (
        "Utility_Package.vhdl",
        "Vhpi_Package.vhdl",
        "sock_pkg.vhdl",
        os.path.basename(vhdl),
        name + "_tb.vhdl",
    ):
        step("ghdl-a " + vhd, ["ghdl", "-a", vhd], scratch)
    step("ghdl-e -Wl,ghdlserver.o", ["ghdl", "-e", "-Wl,ghdlserver.o", name + "_tb"], scratch)

    icm = os.path.join(release, "src", "xspice", "icm")
    step("make", ["make"], icm)  # runMake
    step("make-install", ["make", "install"], icm)  # runMakeInstall


if __name__ == "__main__":
    main()
