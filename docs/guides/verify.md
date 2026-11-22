# Walkthrough: the use-emulating checks (`esimtm verify`, `status --deep`)

## Why checks, on top of probes

A probe asks a tool who it is (`ghdl --version`). A check makes the tool do
the job eSim gives it. Phase 1 showed why that matters: eval F3's mcode GHDL
answers `--version` perfectly and passes a plain `ghdl -a`/`ghdl -e`, and
still breaks NGHDL, because NGHDL links with `ghdl -e -Wl,ghdlserver.o`.
Only a check that links the same way sees it.

## The seven checks (`src/esimtm/verify/__init__.py`)

| Check | Tool | What it does | eSim's own use it copies |
|---|---|---|---|
| ngspice | ngspice-nghdl | `ngspice -b rc_lowpass.cir`; `wrdata` writes v(out); 1 ms and 2 ms must be within 1% of 5(1-e^-t/τ), τ = 1 ms | every simulation runs ngspice in batch mode |
| codemodels | ngspice-nghdl | `codemodel <dir>/ghdl.cm` in ngspice; then load `ivlng.so` with the dynamic loader | spinit loads every `.cm` (spinit:`codemodel ...`); d_cosim loads ivlng |
| ghdl | ghdl | `ghdl -a t.vhdl`, `gcc -c stub.c`, `ghdl -e -Wl,stub.o t` | nghdl/src/model_generation.py:1221 |
| verilator | verilator | NgVeri's flags (`--cc --prefix ... -CFLAGS -fPIC`), then `make -f Vcounter.mk Vcounter__ALL.a` | src/maker/ModelGeneration.py:2099-2160 |
| icarus | iverilog | `iverilog -o tb.vvp tb.v`; `env LD_LIBRARY_PATH=<libdir> vvp tb.vvp`; load libvvp | the Verifier and d_cosim (CosimConfig.py) |
| kicad | kicad | `kicad-cli sch export netlist --format kicadxml` on a one-resistor schematic, with a throwaway `KICAD_CONFIG_HOME` (kicad-cli rewrites `kicad_common.json`) | src/kicadtoNgspice/KicadNetlister.py:285 |
| python | python-pyqt6 | the venv imports PyQt6.QtWidgets, QtSvg, Qsci (already run by the probe) | the GUI's imports |

Every input is ours (`src/esimtm/verify/data/`), never eSim's Examples or
the oracle's: the checks must not be the same test as the ground truth.
Each check runs in a fresh temporary directory, every command through the
runner with a 30 s timeout. All seven take about 2 s in the reference image.

**Optional, `--gui` (D23):** `kicad-gui` opens the one-resistor schematic in
eeschema under `xvfb-run` (`verify/data/kicad_gui.sh`, as eSim runs
`eeschema <file>`, src/projManagement/Kicad.py:92) with a throwaway copy of
`~/.config/kicad`, waits up to 20 s for the editor window (read with
`xwininfo`), and resolves the `eSim_*` rows of the symbol library table for
the KiCad series that runs (`${KICADn_SYMBOL_DIR}` is the packaged symbol
directory, as KiCad 9 itself reported for F14). Skipped without `xvfb-run`
or `xwininfo`. Real runs: H0 pass, F7 and F14 fail (`eval/results/kicad-gui.md`).

Two things learned while building them:
- ngspice's `codemodel` command exits 0 even when the library cannot be
  loaded. The error is only printed, so the check reads the output for
  "couldn't be loaded".
- `ivlng.vpi` cannot be loaded on its own (it needs vvp's VPI symbols, even on
  a healthy install), so only `ivlng.so` is loaded. Loading happens in a child
  Python, so a damaged library crashes that child (F11: SIGBUS), not esimtm.

## How results are used

- `esimtm verify [--profile P]` prints each check: pass/FAIL/skipped, time,
  and a precise message. Exit 1 if any check that ran failed (or, with
  `--profile`, if a profile tool is not installed).
- `esimtm status --deep` runs them and folds failures in: a failed check makes
  its tool BROKEN, with "check <name> failed: ..." as the reason, and the
  earlier state kept in `also`.
- `esimtm install` runs the profile's checks after installing. A failure
  shows the tool as BROKEN and the exit code is 1.

## A traced example: F6 (Verilator 4 ahead on PATH)

1. The probe finds `/usr/local/bin/verilator` first on PATH; `--version`
   says 4.038. `status` says SHADOWED (OUTDATED kept in `also`).
2. `status --deep` calls `check_verilator`:
   1. make is installed, so it goes on;
   2. it copies `counter.v` into a temporary directory;
   3. it runs `/usr/local/bin/verilator -O3 --x-assign fast ... --cc --Mdir obj
      -CFLAGS -fPIC counter.v`. The binary refuses (rc 1, `%Error: Verilator
      4.038 cannot build this model`);
   4. `_Session.run` raises `CheckFailed` with "verilator --cc failed (rc 1):
      %Error: ...". The message takes the first line that mentions an error.
3. `apply_checks` turns verilator into BROKEN, reason "check verilator failed:
   ...", with SHADOWED kept in `also`. The oracle agrees: NgVeri is broken.

## Gate 7 (`eval/gate7/results.md`)

Every development fault and both healthy cases, each in a fresh container:
every check passes on H0 and H1, and on every fault the matching check fails
(F1 and F10 remove the tool, so the check cannot run and reports so). The
four-way table there compares eSim's doctor, `status`, `status --deep` and
the oracle. After the gate, the check code was frozen (git tag
`checks-frozen`); any later change is recorded in `docs/check-changes.md`.

## FAQ

1. **Why not just run eSim's real flows, like the oracle?**
   The oracle is the ground truth we measure against, and it uses eSim's own
   examples. If the checks used the same inputs, they would be graded by
   themselves. The checks are small, our own, run in about 2 s, and only
   need the tools, not a working eSim GUI.

2. **How do you know a check really fails for the right reason?**
   Gate 7 applies each fault in a fresh container and requires the matching
   check to fail, with its message recorded. The same checks pass on the
   healthy image and on the healthy-plus-extra-ngspice image (H1), so they do
   not raise false alarms there.

3. **Why does the ngspice check compare with a formula, not a saved output?**
   An RC step response has an exact answer, v(t) = 5(1 − e^(−t/τ)). Comparing
   with it within 1% tests the simulator itself, not just that it printed
   something.

4. **What does `-Wl,stub.o` prove?**
   That this GHDL can link a foreign object into an elaborated design. NGHDL
   does exactly that with its VHDL socket server (`ghdlserver.o`). The mcode
   backend cannot, and says "option -Wl is not available"; the check turns
   that into a plain message.

5. **Why freeze the checks with a tag?**
   Gate 7's numbers are only meaningful if the checks are not tuned after
   seeing the faults. The `checks-frozen` tag marks the version that was
   measured, and `docs/check-changes.md` lists every later change and why.
