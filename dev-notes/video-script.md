# Demo video script (about 7 minutes)

An optional 5 to 10 minute video for the Task 5 submission. Everything shown
runs in a prepared container, so nothing is installed on the recording
machine.

**Before recording** (once, a few minutes earlier):

```sh
make video-demo                     # fresh esimtm/full-24.04 + eval fault F3, esimtm on PATH
docker exec -it esimtm-demo bash    # the shell to record
```

Use a terminal at least 100 columns wide. Have `docs/design.md` open at
section 12 and `eval/results/dev.md` for the table segment.

| # | Time | Segment |
|---|---|---|
| 1 | 0:00-0:45 | The problem |
| 2 | 0:45-1:45 | `esimtm status` on a broken machine |
| 3 | 1:45-2:45 | `esimtm doctor`: eSim's own doctor disagrees |
| 4 | 2:45-3:15 | The oracle confirms what is broken |
| 5 | 3:15-4:30 | `esimtm plan` and `esimtm install` fix it |
| 6 | 4:30-5:15 | `esimtm status --deep` and the oracle again |
| 7 | 5:15-6:30 | The evaluation table |
| 8 | 6:30-7:00 | Limitations and close |

## 1. The problem (0:00-0:45)

Say: "eSim needs eight external tools, and several have to be a particular
kind: its own ngspice build with its code models, Icarus built with libvvp,
a GHDL with the gcc or llvm backend. A wrong one usually fails late, deep
inside a co-simulation. esimtm checks these tools the way eSim uses them,
fixes them, and shows where eSim's own doctor is wrong."

Show the architecture diagram in `docs/design.md`, section 3, for a few seconds.

## 2. `esimtm status` on a broken machine (0:45-1:45)

Say: "This container has eSim 2.6 installed by its own installer, and one
real-world fault: the ghdl-mcode package, which the plain `ghdl` package
pulls in."

```sh
esimtm status
```

Point at the ghdl row: WRONG_VARIANT, "uses the mcode backend; NGHDL needs
llvm or gcc". Say: "Each tool is found the way eSim finds it: ngspice and
Icarus come from eSim's own config, not from PATH."

## 3. `esimtm doctor`: eSim's own doctor disagrees (1:45-2:45)

```sh
esimtm doctor
```

Scroll to the AGREE column: GHDL is OK for eSim's doctor, NO for esimtm.
Say: "eSim's doctor reads only the first line of `ghdl --version`. The
backend is named on the third line, so the doctor never sees mcode. That is
gap G1, one of seven gaps measured in Phase 1." Show the "Next steps" line.

## 4. The oracle confirms (2:45-3:15)

```sh
ORACLE_FLOWS="simulation nghdl" bash /oracle/eval/oracle.sh
```

Say: "The oracle runs eSim's real flows headless. Simulation passes, NGHDL
fails at `ghdl -e -Wl,ghdlserver.o`, exactly as esimtm said."

## 5. `esimtm plan` and `esimtm install` fix it (3:15-4:30)

```sh
esimtm plan --profile full
esimtm install --profile full --yes
```

Say while it runs (about 10 s): "The plan is one switch-variant action:
purge ghdl-mcode, keep a working backend, with the exact apt commands
shown first. apt runs non-interactively, every step is logged, and a failed
step would be rolled back. Afterwards esimtm probes again and runs its
checks."

## 6. `esimtm status --deep` and the oracle again (4:30-5:15)

```sh
esimtm status --deep
ORACLE_FLOWS="simulation nghdl" bash /oracle/eval/oracle.sh
esimtm log --tail 4
```

Say: "`--deep` uses every tool as eSim does: a simulation checked against
the exact RC answer, the NGHDL `-Wl` link, a Verilator build, Icarus with
libvvp, a KiCad netlist. All pass, in about 1.5 seconds, and the oracle's
NGHDL flow passes again. The log shows every step."

## 7. The evaluation (5:15-6:30)

Show the table in `docs/design.md`, section 12.2.

Say: "Twelve faults that break a flow and five that break nothing, each run
three times in fresh containers, scored against the oracle. esimtm named the
right cause in 12 of 12 with no false alarm; eSim's own doctor in 5. The
ablations show that both the gap rules and the use-emulating checks matter.
`install` repaired 10 of the 12. And six held-out faults, taken from public
eSim reports after the checks were frozen: esimtm caught 3 of the 4 that
could be scored."

## 8. Limitations and close (6:30-7:00)

Say: "Limits: esimtm never deletes a file no package owns, so two faults stay
a manual step by design; it does not check eSim's pip packages, which is
why it missed one held-out fault; Ubuntu 24.04 is the main target; and the
KiCad GUI is not exercised. The held-out faults have the same author as the
tool. Everything here, including the design and the full results, is in the
repository."

**After recording:** `docker rm -f esimtm-demo`.
