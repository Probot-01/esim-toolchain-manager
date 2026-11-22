"""Fault machines for the planner and install tests, composed from real captures.

Each function starts from the full-24.04 capture (tests/corpus.py) and
changes exactly what the eval fault script changes (eval/faults/<F>.sh).
Where the fault needs new command answers, they come from other real
captures (empty-24.04+apt-ngspice, full-24.04+F3) or are written to match
what the fault script installs; each function says which.
"""

from __future__ import annotations

from corpus import FIXTURES, HOME, world

from esimtm.runner import Result, load_fixture

NGHDL = f"{HOME}/nghdl-simulator"
APT_24 = FIXTURES / "empty-24.04+apt-ngspice"
F3 = FIXTURES / "full-24.04+F3"
TREE = f"{HOME}/eSim"


def _unowned(run, path):
    run.add(Result(("dpkg", "-S", path), 1, "", f"dpkg-query: no path found matching {path}\n"))


def f2():
    """Ubuntu's mcode ghdl binary at /usr/local/bin/ghdl (banner and smoke from the F3 capture)."""
    fs, run = world("full-24.04")
    fs.add("/usr/local/bin/ghdl")
    _unowned(run, "/usr/local/bin/ghdl")
    banner = load_fixture(F3 / "usr_bin_ghdl_--version.json")
    run.add(Result(("/usr/local/bin/ghdl", "--version"), 0, banner.stdout, ""))
    for step in ("-a_t.vhdl", "-e_t"):
        smoke = load_fixture(F3 / f"usr_bin_ghdl_{step}.json")
        run.add(Result(("/usr/local/bin/ghdl", *smoke.argv[1:]), smoke.rc, smoke.stdout, ""))
    return fs, run


def f3():
    return world("full-24.04", "full-24.04+F3")


def f4():
    """ghdl-gcc removed: the wrapper falls back to llvm, which cannot load libLLVM
    (the same llvm banner and failing smoke as the analog-24.04 capture)."""
    fs, run = world("full-24.04")
    analog = FIXTURES / "analog-24.04"
    for name in ("usr_bin_ghdl_--version.json", "usr_bin_ghdl_-a_t.vhdl.json",
                 "usr_bin_ghdl_-e_t.json"):  # fmt: skip
        run.add(load_fixture(analog / name))
    return fs, run


def f5():
    """apt's iverilog (no libvvp) in [COSIM]. Its banner is written to match iverilog 12.0."""
    fs, run = world("full-24.04")
    cfg = f"{HOME}/.nghdl/config.ini"
    text = fs.read_text(cfg)
    text = text.replace(f"IVERILOG = {NGHDL}/iverilog/bin/iverilog", "IVERILOG = /usr/bin/iverilog")
    text = text.replace(f"VVP = {NGHDL}/iverilog/bin/vvp", "VVP = /usr/bin/vvp")
    text = text.replace(f"IVERILOG_LIB = {NGHDL}/iverilog/lib\n", "")
    fs.add(cfg, text)
    for tool in ("iverilog", "vvp"):
        fs.add(f"/usr/bin/{tool}")
        run.add(Result(("dpkg", "-S", f"/usr/bin/{tool}"), 0, f"iverilog: /usr/bin/{tool}\n", ""))
    fs.add("/usr/lib/x86_64-linux-gnu/libz.so.1")
    run.add(Result(("/usr/bin/iverilog", "-V"), 0, "Icarus Verilog version 12.0 (stable) ()\n", ""))
    run.add(
        Result(
            ("env", "LD_LIBRARY_PATH=/usr/lib", "/usr/bin/vvp", "-V"),
            0,
            "",
            "Icarus Verilog runtime version 12.0 (stable) ()\n",
        )
    )
    return fs, run


def f6():
    """eval F6's emulated Verilator 4.038 at /usr/local/bin/verilator (the shim's own banner)."""
    fs, run = world("full-24.04")
    fs.add("/usr/local/bin/verilator")
    _unowned(run, "/usr/local/bin/verilator")
    run.add(
        Result(
            ("/usr/local/bin/verilator", "--version"),
            0,
            "Verilator 4.038 2020-07-11 rev v4.036-114-g0cd4a57ad\n",
            "",
        )
    )
    return fs, run


def f8():
    """NGHDL_HOME removed from ~/.nghdl/config.ini; apt ngspice 42 at /usr/bin/ngspice
    (dpkg -S and --version answers from the empty-24.04+apt-ngspice capture)."""
    fs, run = world("full-24.04")
    cfg = f"{HOME}/.nghdl/config.ini"
    fs.add(cfg, "\n".join(ln for ln in fs.read_text(cfg).splitlines() if "NGHDL_HOME =" not in ln))
    del fs.links["/usr/bin/ngspice"]
    fs.add("/usr/bin/ngspice")
    for name in ("dpkg_-S_usr_bin_ngspice.json", "usr_bin_ngspice_--version.json"):
        run.add(load_fixture(APT_24 / name))
    return fs, run


def f11():
    """ivlng.so and ivlng.vpi cut in half (a minimal ELF header stands in for the content)."""
    from test_hostfs import elf64

    fs, run = world("full-24.04")
    whole = elf64(shoff=4360)
    for name in ("ivlng.so", "ivlng.vpi"):
        fs.add(f"{NGHDL}/install_dir/lib/ngspice/{name}", whole[: len(whole) // 2])
    return fs, run


def f1():
    """eval F1: eSim's ngspice binary and the /usr/bin/ngspice link to it removed."""
    fs, run = world("full-24.04")
    del fs.files[f"{NGHDL}/install_dir/bin/ngspice"]
    fs.links.pop("/usr/bin/ngspice", None)
    return fs, run


def f12():
    """eval F12: the ghdl.cm code model deleted."""
    fs, run = world("full-24.04")
    del fs.files[f"{NGHDL}/install_dir/lib/ngspice/ghdl.cm"]
    return fs, run


def f13():
    return world("full-24.04", "full-24.04+F13")


def f15():
    """make removed."""
    fs, run = world("full-24.04")
    del fs.files["/usr/bin/make"]
    return fs, run


def kicad10():
    """KiCad 10.0.8 instead of 9 (eval F7: still exports netlists)."""
    fs, run = world("full-24.04")
    run.add(Result(("/usr/bin/kicad-cli", "version"), 0, "10.0.8\n", ""))
    return fs, run


def with_esim_tree(fs):
    """An eSim tree that has nghdl/install-nghdl.sh (as a downloaded eSim would)."""
    fs.add(f"{TREE}/nghdl/install-nghdl.sh", "#!/bin/bash\n")
    fs.add(f"{TREE}/src/frontEnd/Application.py", "")
    return fs


FAULTS = {
    "F1": f1,
    "F2": f2,
    "F3": f3,
    "F4": f4,
    "F5": f5,
    "F6": f6,
    "F8": f8,
    "F11": f11,
    "F12": f12,
    "F13": f13,
    "F15": f15,
    "kicad10": kicad10,
}
