#!/usr/bin/env python3
"""d_cosim (Icarus + ivlng) end-to-end check, using eSim's own test vehicle.

Called by eval/oracle.sh with the system python3 (stdlib only; esimtm and eSim
are NOT imported). eSim's Examples/ has no d_cosim project, so the design and
netlist come from eSim's own end-to-end test,
src/maker/tests/test_dcosim_simulation.py at the pinned commit. They are read
out of that file's source text with `ast`, not imported.

Tools are resolved the way src/maker/CosimConfig.py does:
  ngspice : $ESIM_NGSPICE -> [NGHDL] NGHDL_HOME/install_dir/bin/ngspice -> PATH
  iverilog: $ESIM_IVERILOG -> [COSIM] IVERILOG -> <running eSim>/library/bin/iverilog/bin -> PATH
  libdir  : $ESIM_IVERILOG_LIB -> [COSIM] IVERILOG_LIB -> <iverilog prefix>/lib
            (the first two only if they are directories, as CosimConfig does)
  vvp dir : [COSIM] VVP -> next to iverilog
  loader  : LD_LIBRARY_PATH = ngspice dir : libdir : vvp dir (the test's LOADER_DIRS)
Build: `iverilog -g2012 -o dccount dccount.v` (maker/hdl/icarus.run_iverilog).
Run:   copy <codemodel dir>/ivlng.vpi next to the netlist, `ngspice -b`.
Pass:  the bare counter counts [2, 4, 6, 8, 10, 12, 14], which is exactly
       what test_unwrapped_design_double_clocks_the_design asserts.

Usage: oracle_dcosim.py <pristine eSim tree> <workdir> [running eSim tree]
Prints "STEP <name> ok|fail" lines and a final "COUNTS ..." line.
"""

import ast
import os
import re
import shutil
import subprocess
import sys
from configparser import ConfigParser

TEST = "src/maker/tests/test_dcosim_simulation.py"


def cfg(section, key):
    p = ConfigParser()
    try:
        p.read(os.path.expanduser("~/.nghdl/config.ini"))
        return p.get(section, key) or None
    except Exception:  # noqa: BLE001
        return None


def resolve_ngspice():
    env = os.environ.get("ESIM_NGSPICE")
    if env and os.path.isfile(env):
        return env
    home = cfg("NGHDL", "NGHDL_HOME")
    if home:
        cand = os.path.join(home, "install_dir", "bin", "ngspice")
        if os.path.isfile(cand):
            return cand
    return shutil.which("ngspice")


def resolve_iverilog(esim_home):
    env = os.environ.get("ESIM_IVERILOG")
    if env and os.path.isfile(env):
        return env
    c = cfg("COSIM", "IVERILOG")
    if c and os.path.isfile(c):
        return c
    bundled = os.path.join(esim_home or "", "library", "bin", "iverilog", "bin", "iverilog")
    if esim_home and os.path.isfile(bundled):
        return bundled
    return shutil.which("iverilog")


def fail(name, why):
    print(f"STEP {name} fail ({why})", flush=True)
    sys.exit(1)


def main():
    pristine, work = sys.argv[1], os.path.abspath(sys.argv[2])
    os.makedirs(work, exist_ok=True)
    tree = ast.parse(open(os.path.join(pristine, TEST)).read())
    consts = {
        t.id: n.value.value
        for n in tree.body
        if isinstance(n, ast.Assign)
        for t in n.targets
        if isinstance(t, ast.Name)
        and isinstance(n.value, ast.Constant)
        and isinstance(n.value.value, str)
    }
    counter_v, netlist = consts["COUNTER_V"], consts["NETLIST"]
    print("STEP extract ok", flush=True)

    ngspice = resolve_ngspice()
    if not ngspice:
        fail("resolve-ngspice", "no ngspice")
    # CosimConfig._repo_root() is the RUNNING eSim tree (the one /usr/bin/esim
    # launches), not ~/.esim/config.ini eSim_HOME. oracle.sh passes it in.
    esim_home = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
    iverilog = resolve_iverilog(esim_home)
    if not iverilog:
        fail("resolve-iverilog", "no iverilog")
    print(f"STEP resolve ok ngspice={ngspice} iverilog={iverilog}", flush=True)

    prefix = os.path.dirname(os.path.dirname(os.path.realpath(iverilog)))
    # CosimConfig.iverilog_libdir() (CC:319-338): an env or config value that is not
    # a directory is skipped, not used. Before the final audit this took the config
    # value as written, so a stale IVERILOG_LIB failed here although eSim (and its own
    # test_dcosim_simulation.py) still ran: see docs/check-changes.md.
    env_lib, cfg_lib = os.environ.get("ESIM_IVERILOG_LIB"), cfg("COSIM", "IVERILOG_LIB")
    libdir = next(
        (d for d in (env_lib, cfg_lib) if d and os.path.isdir(d)), os.path.join(prefix, "lib")
    )
    vvp = cfg("COSIM", "VVP") or os.path.join(os.path.dirname(iverilog), "vvp")
    real_ng = os.path.realpath(ngspice)
    cmdir = os.path.join(os.path.dirname(os.path.dirname(real_ng)), "lib", "ngspice")
    loader = [
        d
        for d in (os.path.dirname(ngspice), libdir, os.path.dirname(vvp))
        if d and os.path.isdir(d)
    ]
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = os.pathsep.join(loader + [env.get("LD_LIBRARY_PATH", "")])

    open(os.path.join(work, "dccount.v"), "w").write(counter_v)
    r = subprocess.run(
        [iverilog, "-g2012", "-o", "dccount", "dccount.v"],
        cwd=work,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=300,
    )
    if r.returncode != 0 or not os.path.isfile(os.path.join(work, "dccount")):
        fail("iverilog", (r.stderr or r.stdout).strip()[-200:] or f"rc={r.returncode}")
    print("STEP iverilog ok", flush=True)

    vpi = os.path.join(cmdir, "ivlng.vpi")
    if not os.path.isfile(vpi):
        fail("ivlng.vpi", f"missing {vpi}")
    shutil.copy(vpi, work)
    out = os.path.join(work, "raw.txt")
    open(os.path.join(work, "raw.cir"), "w").write(netlist.replace("OUTFILE", "raw.txt"))
    try:
        r = subprocess.run(
            [ngspice, "-b", "raw.cir"],
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        fail("ngspice", "timeout")
    if r.returncode != 0 or not os.path.isfile(out):
        tail = (r.stdout + r.stderr).strip().splitlines()[-3:]
        fail("ngspice", f"rc={r.returncode} " + " | ".join(tail)[-240:])
    print("STEP ngspice ok", flush=True)

    names, rows = None, []
    for line in open(out, errors="replace"):
        tok = line.strip()
        if tok.startswith("Index"):
            names = tok.split()[1:]
            continue
        if names and re.match(r"^\d+\s", tok):
            vals = tok.split()[1 : len(names) + 1]
            if len(vals) == len(names):
                rows.append([float(v) for v in vals])
    if not names:
        fail("decode", "no data block")
    idx = {n: i for i, n in enumerate(names)}
    counts = []
    for k in range(7):
        when, latest = 2.05e-3 + k * 1e-3, None
        for row in rows:
            if row[idx["time"]] > when:
                break
            latest = row
        v = 0
        for b in ("c3", "c2", "c1", "c0"):
            v = (v << 1) | (1 if latest[idx[b]] > 2.5 else 0)
        counts.append(v)
    print("COUNTS " + " ".join(map(str, counts)), flush=True)
    if counts != [2, 4, 6, 8, 10, 12, 14]:
        fail("decode", f"counts {counts}")
    print("STEP decode ok", flush=True)


if __name__ == "__main__":
    main()
