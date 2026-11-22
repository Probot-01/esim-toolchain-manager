"""A FakeRunner that also answers the use-emulating checks' commands.

Probe commands still come from the recorded fixtures. The check commands
(ngspice -b on our netlists, ghdl -a/-e, verilator, make, iverilog/vvp,
kicad-cli, loading a library) are answered the way the real tools answered
them in esimtm/full-24.04 (tried by hand, see the verify/data commit), and
write the files the real tools write (vout.txt, the archive, net.xml).

``fail`` names checks whose tool should misbehave, each the way the matching
eval fault makes the real tool misbehave.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from esimtm.runner import FakeRunner, Result, UnknownCommand


def _vout() -> str:
    rows = []
    for i in range(0, 3001):
        t = i * 1e-6
        rows.append(f" {t:.8e}  {5 * (1 - math.exp(-t / 1e-3)):.8e} ")
    return "\n".join(rows) + "\n"


class CheckRunner(FakeRunner):
    def __init__(self, base: FakeRunner, fail: set[str] | frozenset[str] = frozenset()):
        super().__init__()
        self._results = dict(base._results)
        self.fail = set(fail)

    def run(self, argv, timeout=None, env=None, cwd=None):
        try:
            return super().run(argv, timeout, env, cwd)
        except UnknownCommand:
            pass
        argv = tuple(str(a) for a in argv)
        res = self._check_answer(argv, Path(cwd) if cwd else None)
        if res is None:
            raise UnknownCommand(argv)
        return res

    def _ok(self, argv, out="", rc=0, err=""):
        return Result(argv, rc, out, err)

    def _check_answer(self, argv, cwd):  # noqa: C901 - one branch per tool
        f = self.fail
        if argv[1:] == ("-b", "rc_lowpass.cir"):
            if "ngspice" in f:
                return self._ok(argv, rc=1, err="Error: no such device\n")
            (cwd / "vout.txt").write_text(_vout())
            return self._ok(argv, "No. of Data Rows : 3023\nngspice-45 done\n")
        if argv[1:] == ("-b", "cm.cir"):
            if "codemodels" in f:
                return self._ok(argv, "ngspice-45 done\n", 0,
                                "Error: Library .../ghdl.cm couldn't be loaded!\n")  # fmt: skip
            return self._ok(argv, "\nCircuit: * esimtm verify: load ghdl.cm\n\nngspice-45 done\n")
        if argv[:2] == (sys.executable, "-c") and "ctypes" in argv[2]:
            if ("codemodels" in f and "ivlng" in argv[3]) or (
                "icarus" in f and "libvvp" in argv[3]
            ):
                return self._ok(argv, rc=135, err="Bus error\n")
            return self._ok(argv)
        if len(argv) == 3 and argv[1:] == ("-a", "t.vhdl"):
            return self._ok(argv)
        if argv[1:] == ("-c", "stub.c", "-o", "stub.o"):
            return self._ok(argv)
        if argv[1:] == ("-e", "-Wl,stub.o", "t"):
            if "ghdl" in f:
                return self._ok(argv, rc=1, err="ghdl:error: option -Wl is not available when"
                                " ghdl is not configured with gcc or llvm\n")  # fmt: skip
            return self._ok(argv)
        if argv[-1] == "counter.v":
            if "verilator" in f:
                return self._ok(argv, rc=1, err="%Error: Verilator 4.038 cannot build this model\n")
            return self._ok(argv)
        if argv[1:] == ("-C", "obj", "-f", "Vcounter.mk", "Vcounter__ALL.a"):
            (cwd / "obj").mkdir(exist_ok=True)
            (cwd / "obj" / "Vcounter__ALL.a").write_bytes(b"!<arch>\n")
            return self._ok(argv, "make: Leaving directory\n")
        if argv[1:] == ("-o", "tb.vvp", "tb.v"):
            return self._ok(argv)
        if argv[0] == "env" and argv[-1] == "tb.vvp":
            return self._ok(argv, "ESIMTM_IVERILOG_OK 5\ntb.v:10: $finish called at 0 (1s)\n")
        core = tuple(a for a in argv[1:] if "=" not in a) if argv[0] == "env" else argv
        if core[1:4] == ("sch", "export", "netlist"):
            (cwd / "net.xml").write_text('<export version="E">\n<comp ref="R1">\n</export>\n')
            return self._ok(argv)
        return None
