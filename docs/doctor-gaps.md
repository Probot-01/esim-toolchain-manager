# eSim doctor gap audit (T1.5)

How well does eSim 2.6's own toolchain doctor (`esim --doctor`, i.e.
`src/maker/ToolchainCheck.py`) tell a broken install from a working one?
Measured 2026-11-21 on `esimtm/full-24.04:d86c189` (eSim at
`d86c1891b4e1aced7ce84b910d6fba17025bd87c`).

- **Ground truth** is the oracle (`eval/oracle.sh`). It runs eSim's real flows
  headless; see `eval/oracle_truth.md` for the matrix (3 runs, no flaky
  flows).
- **Doctor verdict** is `esim --doctor`, run on the same fault in its own
  fresh container (`eval/doctor/<case>.txt`).
- Citations are `file:line` in the pinned checkout. TC = `src/maker/ToolchainCheck.py`,
  CC = `src/maker/CosimConfig.py`, IE = `Ubuntu/install-eSim.sh`,
  IN = `nghdl/install-nghdl.sh`.

Categories:
- **caught**: the doctor flags it and names the right cause.
- **vague**: it flags something, but the cause or fix it gives is wrong or
  misleading.
- **missed**: the oracle says a flow is broken and the doctor says "All checks
  passed".
- **false alarm**: the doctor flags a problem but every flow works.

## Result

| Case | Fault | Oracle: broken flows | Doctor | Verdict |
|---|---|---|---|---|
| H0 | healthy | none | all OK | correct (no alarm) |
| H1 | healthy + extra ngspice in /opt | none | all OK | correct (no alarm) |
| F1 | ngspice removed | simulation, dcosim, nghdl | ngspice, code-model dir, ivlng, ghdl.cm MISSING | **caught** |
| F2 | mcode GHDL in /usr/local/bin shadows apt ghdl | nghdl | GHDL `[OK]` (path `/usr/local/bin/ghdl`) | **missed** |
| F3 | ghdl-mcode installed, wrapper picks mcode | nghdl | GHDL `[OK]` | **missed** |
| F4 | ghdl-llvm active, libLLVM soname missing | nghdl | GHDL `[OK]` | **missed** |
| F5 | apt iverilog (no libvvp) in [COSIM] | dcosim | libvvp MISSING | **caught** |
| F6 | Verilator 4 ahead on PATH *(emulated)* | ngveri | Verilator `[OK]`, "found: Verilator 4.038" | **missed** |
| F7 | KiCad 10 | none | all OK | *dropped, breaks no flow* |
| F8 | NGHDL_HOME removed + apt ngspice on PATH | dcosim, nghdl, ngveri | ngspice `[OK]` (apt 42); code-model dir, ivlng, ghdl.cm, release tree MISSING | **vague** |
| F9 | ~/.esim/config.ini → deleted tree | none | all OK | *dropped, breaks no flow* |
| F10 | verilator removed | ngveri | Verilator MISSING | **caught** |
| F11 | ivlng truncated to half | dcosim | ivlng `[OK]` "found" | **missed** |
| F12 | ghdl.cm deleted | nghdl | ghdl.cm MISSING | **caught** |
| F13 | PyQt6.QtSvg missing | gui | all OK | **missed** |
| F14 | sym-lib-table row with ${KICAD6_SYMBOL_DIR} | none | all OK | *dropped, breaks no flow* |
| F15 | make removed | nghdl, ngveri | make MISSING | **caught** |

**Counts over the 12 faults that break a flow:** caught 5 (F1, F5, F10, F12,
F15) · vague 1 (F8) · missed 6 (F2, F3, F4, F6, F11, F13) · false alarm 0.
For the 5 cases that break nothing (H0, H1, F7, F9, F14), the doctor said all
OK every time. That is correct, so there are no false alarms.

## Confirmed gaps

Each gap below is reproduced by the case named.

### G1. The mcode check reads only the first line of `ghdl --version` (F2, F3): CONFIRMED

`_check_ghdl` calls `_run_version([ghdl, '--version'])` with no `match=`
(TC:286). `_run_version` then returns `lines[0]` (TC:94-100), and the mcode
test is `'mcode' in version.lower()` (TC:287). GHDL names its backend on line
3, not line 1:

```
GHDL 4.1.0 (Ubuntu 4.1.0+dfsg-0ubuntu2.1) [Dunoon edition]
 Compiled with GNAT Version: 13.3.0
 static elaboration, mcode JIT code generator
```

So `mcode` is never in the string tested, and the hint at TC:294-300 can
never fire. In F2 and F3, the doctor prints exactly that first line under
`[OK] GHDL`, while the oracle's NGHDL flow fails at
`ghdl -e -Wl,ghdlserver.o`. That is the failure IN:30-33 and TC:295-298
describe. The installer's own check gets this right because it greps the
whole output (IN:243, IN:484).

### G2. A GHDL that shadows the apt one is not flagged (F2)

`_find_tool('ghdl')` is `shutil.which` (TC:132-146), so it reports
`/usr/local/bin/ghdl` without comment. The installer treats
`/usr/local/bin/ghdl` as a known hazard and asks about it (IE:794-806); the
doctor doesn't. Even with G1 fixed, a non-mcode but stale `/usr/local` GHDL
would still pass.

### G3. GHDL is never asked to compile (F4)

The doctor only runs `ghdl --version` (TC:284-307). On 24.04 the ghdl-llvm
driver answers `--version`, but its backend can't load
`libLLVM-18.so.18.1`. The installer knows this and runs a compile smoke test
(`ghdl_smoke`, IN:199-213, IN:250-258); the doctor doesn't. In F4 the oracle
fails at the first `ghdl -a`, and the doctor says OK.

### G4. Tool versions are printed but never compared (F6, F8)

Every tool check is `ok=bool(path)`: Verilator TC:254-256, ngspice
TC:154/TC:160. The version string only goes into `detail`. eSim's minimums
are written elsewhere: Verilator 5 (IE:734-736) and ngspice >= 44 for ivlng
(CC:9, TC:192). In F6 the doctor shows `found: Verilator 4.038` under `[OK]`.
In F8 it shows `found: ** ngspice-42` under `[OK]` (apt's 42, below 44).

### G5. A code model only has to exist (F11)

`ivlng` passes when any file name starts with `ivlng` (TC:184-185). `ghdl.cm`
passes when the name is in the listing (TC:196). Nothing loads them. In F11
(ivlng.so/.vpi cut in half) the doctor says `[OK] ivlng ... found`, and
d_cosim fails at the first simulation.

### G6. A missing NGHDL_HOME is blamed on a missing simulator build (F8)

When `[NGHDL] NGHDL_HOME` is gone, `ngspice_binary()` silently falls back to
PATH (CC:94-99) and finds apt ngspice 42. Reading `RELEASE` also fails,
because it interpolates `%(NGHDL_HOME)s`. `_cfg_get` swallows that error
(CC:51-59), so the doctor prints
`<config [NGHDL] RELEASE unset>  home=?` (TC:332-333). The fix hints say
"Reinstall the eSim simulator build" (TC:179-181, TC:190-193). But the
simulator build is still on disk, untouched. The real cause, a broken
`~/.nghdl/config.ini`, is never named, and a reinstall is far more than this
needs. That is why F8 counts as *vague*, not caught.

### G7. Nothing checks the GUI toolkit (F13)

`run_checks` (TC:374-388) covers the simulation toolchain only. There is no
PyQt6/QtSvg probe. The installer checks those imports at install time
(IE:878-883: "PyQt6.QtSvg import failed — eSim GUI will not start"). With
QtSvg removed, `esim --doctor` still prints "All checks passed". Meanwhile
`esim` prints `Error:  cannot import name 'QtSvg' from 'PyQt6'` and exits at
once, with rc 0 and no window (oracle `gui` flow: `ModuleNotFoundError: No
module named 'PyQt6.QtSvg'`). The doctor gets through because `--doctor`
runs before that import. A user who runs `esim --doctor` because the GUI
won't open is told everything is fine.

## Not counted as gaps

- **KiCad is not checked at all** (no KiCad entry in TC:374-388). No fault in
  this set made a KiCad flow fail. F7 (KiCad 10.0.8) and F14 (an unrewritten
  `${KICAD6_SYMBOL_DIR}` row) both left the netlist export working. So this is
  recorded as an observation, not a reproduced gap.
- **F9** (config.ini points at a deleted tree) breaks nothing on purpose: eSim
  takes its resources from the running tree, not from `eSim_HOME`
  (`src/maker/Appconfig.py:9-17`).

## Caught correctly, for reference

F1: TC:152-166 and the code-model checks TC:169-205 (prefix of the resolved
ngspice). F5: libvvp TC:232-242. F10: Verilator TC:249-261. F12: ghdl.cm
TC:196-204. F15: make TC:263-271.
