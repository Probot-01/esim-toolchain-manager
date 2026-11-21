# Gate 3 results

Written by `eval/gate3.py` (`make gate3`). Each case ran in a fresh
`esimtm/<image>:d86c189` container; states come from `tools/observe.py`
running there. Expected states: `tests/data/gate3_expected.json`.

## Expected vs actual, every tool

| Case | Tool | Expected | Actual | also | Match |
|---|---|---|---|---|---|
| empty-24.04 | gcc | MISSING | MISSING |  | yes |
| empty-24.04 | ghdl | MISSING | MISSING |  | yes |
| empty-24.04 | iverilog | MISSING | MISSING |  | yes |
| empty-24.04 | kicad | MISSING | MISSING |  | yes |
| empty-24.04 | make | MISSING | MISSING |  | yes |
| empty-24.04 | ngspice-nghdl | MISSING | MISSING |  | yes |
| empty-24.04 | python-pyqt6 | MISSING | MISSING |  | yes |
| empty-24.04 | verilator | MISSING | MISSING |  | yes |
| empty-26.04 | gcc | MISSING | MISSING |  | yes |
| empty-26.04 | ghdl | MISSING | MISSING |  | yes |
| empty-26.04 | iverilog | MISSING | MISSING |  | yes |
| empty-26.04 | kicad | MISSING | MISSING |  | yes |
| empty-26.04 | make | MISSING | MISSING |  | yes |
| empty-26.04 | ngspice-nghdl | MISSING | MISSING |  | yes |
| empty-26.04 | python-pyqt6 | MISSING | MISSING |  | yes |
| empty-26.04 | verilator | MISSING | MISSING |  | yes |
| analog-24.04 | gcc | OK | OK |  | yes |
| analog-24.04 | ghdl | BROKEN | BROKEN |  | yes |
| analog-24.04 | iverilog | MISSING | MISSING |  | yes |
| analog-24.04 | kicad | OK | OK |  | yes |
| analog-24.04 | make | OK | OK |  | yes |
| analog-24.04 | ngspice-nghdl | MISSING | MISSING |  | yes |
| analog-24.04 | python-pyqt6 | MISSING | MISSING |  | yes |
| analog-24.04 | verilator | OK | OK |  | yes |
| full-24.04 | gcc | OK | OK |  | yes |
| full-24.04 | ghdl | OK | OK |  | yes |
| full-24.04 | iverilog | OK | OK |  | yes |
| full-24.04 | kicad | OK | OK |  | yes |
| full-24.04 | make | OK | OK |  | yes |
| full-24.04 | ngspice-nghdl | OK | OK |  | yes |
| full-24.04 | python-pyqt6 | OK | OK |  | yes |
| full-24.04 | verilator | OK | OK |  | yes |
| F2 | gcc | OK | OK |  | yes |
| F2 | ghdl | WRONG_VARIANT | WRONG_VARIANT | SHADOWED | yes |
| F2 | iverilog | OK | OK |  | yes |
| F2 | kicad | OK | OK |  | yes |
| F2 | make | OK | OK |  | yes |
| F2 | ngspice-nghdl | OK | OK |  | yes |
| F2 | python-pyqt6 | OK | OK |  | yes |
| F2 | verilator | OK | OK |  | yes |
| F3 | gcc | OK | OK |  | yes |
| F3 | ghdl | WRONG_VARIANT | WRONG_VARIANT |  | yes |
| F3 | iverilog | OK | OK |  | yes |
| F3 | kicad | OK | OK |  | yes |
| F3 | make | OK | OK |  | yes |
| F3 | ngspice-nghdl | OK | OK |  | yes |
| F3 | python-pyqt6 | OK | OK |  | yes |
| F3 | verilator | OK | OK |  | yes |
| F4 | gcc | OK | OK |  | yes |
| F4 | ghdl | BROKEN | BROKEN |  | yes |
| F4 | iverilog | OK | OK |  | yes |
| F4 | kicad | OK | OK |  | yes |
| F4 | make | OK | OK |  | yes |
| F4 | ngspice-nghdl | OK | OK |  | yes |
| F4 | python-pyqt6 | OK | OK |  | yes |
| F4 | verilator | OK | OK |  | yes |
| F6 | gcc | OK | OK |  | yes |
| F6 | ghdl | OK | OK |  | yes |
| F6 | iverilog | OK | OK |  | yes |
| F6 | kicad | OK | OK |  | yes |
| F6 | make | OK | OK |  | yes |
| F6 | ngspice-nghdl | OK | OK |  | yes |
| F6 | python-pyqt6 | OK | OK |  | yes |
| F6 | verilator | SHADOWED | SHADOWED | OUTDATED | yes |
| F8 | gcc | OK | OK |  | yes |
| F8 | ghdl | OK | OK |  | yes |
| F8 | iverilog | OK | OK |  | yes |
| F8 | kicad | OK | OK |  | yes |
| F8 | make | OK | OK |  | yes |
| F8 | ngspice-nghdl | WRONG_VARIANT | WRONG_VARIANT | OUTDATED | yes |
| F8 | python-pyqt6 | OK | OK |  | yes |
| F8 | verilator | OK | OK |  | yes |
| F11 | gcc | OK | OK |  | yes |
| F11 | ghdl | OK | OK |  | yes |
| F11 | iverilog | OK | OK |  | yes |
| F11 | kicad | OK | OK |  | yes |
| F11 | make | OK | OK |  | yes |
| F11 | ngspice-nghdl | BROKEN | BROKEN |  | yes |
| F11 | python-pyqt6 | OK | OK |  | yes |
| F11 | verilator | OK | OK |  | yes |
| F13 | gcc | OK | OK |  | yes |
| F13 | ghdl | OK | OK |  | yes |
| F13 | iverilog | OK | OK |  | yes |
| F13 | kicad | OK | OK |  | yes |
| F13 | make | OK | OK |  | yes |
| F13 | ngspice-nghdl | OK | OK |  | yes |
| F13 | python-pyqt6 | BROKEN | BROKEN |  | yes |
| F13 | verilator | OK | OK |  | yes |

## Faults: esimtm vs eSim's doctor

Doctor (live) is ToolchainCheck run by the adapter in the same container,
per tool. Doctor (Phase 1) is the saved `esim --doctor` report for the fault.

| Fault | Tool | esimtm | Doctor (live) | Doctor (Phase 1 report) | Reason (esimtm) |
|---|---|---|---|---|---|
| F2 | ghdl | WRONG_VARIANT | OK | all OK | /usr/local/bin/ghdl uses the mcode backend; NGHDL needs llvm or gcc (`ghdl -e -Wl,...` fails with mcode) |
| F3 | ghdl | WRONG_VARIANT | OK | all OK | /usr/bin/ghdl uses the mcode backend; NGHDL needs llvm or gcc (`ghdl -e -Wl,...` fails with mcode) |
| F4 | ghdl | BROKEN | OK | all OK | /usr/bin/ghdl cannot compile a one-line VHDL entity: /usr/lib/ghdl/llvm/ghdl1-llvm: error while loading shared libraries: libLLVM-18.so.18.1: cannot open shared object file: No such file or directory |
| F6 | verilator | SHADOWED | OK | all OK | /usr/local/bin/verilator (not from any package) comes first on PATH and hides /usr/bin/verilator (package verilator) |
| F8 | ngspice-nghdl | WRONG_VARIANT | flags it | MISSING: codemodel_dir, ivlng, ghdl_cm, nghdl_release | eSim would run apt's ngspice (/usr/bin/ngspice, version 42), not eSim's NGHDL build: no ghdl.cm and no ivlng. eSim's build is still at /home/esim/nghdl-simulator, but ~/.nghdl/config.ini has no [NGHDL] NGHDL_HOME, so eSim fell back to PATH. Restore NGHDL_HOME; no rebuild needed |
| F11 | ngspice-nghdl | BROKEN | OK | all OK | damaged code model(s) in /home/esim/nghdl-simulator/install_dir/lib/ngspice: ivlng.so, ivlng.vpi (truncated: the ELF section table is past the end of the file) |
| F13 | python-pyqt6 | BROKEN | no check | all OK | eSim's venv (/home/esim/.esim/env/bin/python3) cannot import PyQt6.QtSvg: ModuleNotFoundError: No module named 'PyQt6.QtSvg' |
