# Gate 7 results

Every case ran in a fresh `esimtm/full-24.04:d86c189` container: the eval fault
script, then `esimtm --json status` and `esimtm --json status --deep`.
Written by `eval/gate7.py`. Doctor = eSim's `esim --doctor` in Phase 1
(`eval/doctor/`); oracle = eSim's real flows (`eval/oracle_truth.json`).

## Each check on each case

`pass` / `FAIL`; `-` = the tool is not installed, so the check could not run.
**Bold** = the check this fault must break (the gate).

| Case | ngspice | codemodels | ghdl | verilator | icarus | kicad | python | --deep time |
|---|---|---|---|---|---|---|---|---|
| H0 | pass | pass | pass | pass | pass | pass | pass | 1.5 s |
| H1 | pass | pass | pass | pass | pass | pass | pass | 1.7 s |
| F1 | **-** | **-** | pass | pass | pass | pass | pass | 1.5 s |
| F2 | pass | pass | **FAIL** | pass | pass | pass | pass | 1.4 s |
| F3 | pass | pass | **FAIL** | pass | pass | pass | pass | 1.5 s |
| F4 | pass | pass | **FAIL** | pass | pass | pass | pass | 1.4 s |
| F5 | pass | pass | pass | pass | **FAIL** | pass | pass | 1.5 s |
| F6 | pass | pass | pass | **FAIL** | pass | pass | pass | 1.0 s |
| F7 | pass | pass | pass | pass | pass | pass | pass | 2.0 s |
| F8 | pass | **FAIL** | pass | pass | pass | pass | pass | 1.6 s |
| F9 | pass | pass | pass | pass | pass | pass | pass | 1.5 s |
| F10 | pass | pass | pass | **-** | pass | pass | pass | 1.0 s |
| F11 | pass | **FAIL** | pass | pass | pass | pass | pass | 1.6 s |
| F12 | pass | **FAIL** | pass | pass | pass | pass | pass | 2.1 s |
| F13 | pass | pass | pass | pass | pass | pass | **FAIL** | 1.6 s |
| F14 | pass | pass | pass | pass | pass | pass | pass | 1.6 s |
| F15 | pass | pass | pass | **FAIL** | pass | pass | pass | 1.3 s |

## Four verdicts per case

| Case | eSim doctor | esimtm status | esimtm status --deep | oracle |
|---|---|---|---|---|
| H0 | all OK | all OK | all OK | all pass |
| H1 | all OK | all OK | all OK | all pass |
| F1 | flags ngspice, codemodel_dir, ivlng, ghdl_cm | ngspice-nghdl MISSING | ngspice-nghdl MISSING | breaks simulation, nghdl, dcosim |
| F2 | all OK | ghdl WRONG_VARIANT | ghdl BROKEN | breaks nghdl |
| F3 | all OK | ghdl WRONG_VARIANT | ghdl BROKEN | breaks nghdl |
| F4 | all OK | ghdl BROKEN | ghdl BROKEN | breaks nghdl |
| F5 | flags libvvp | iverilog WRONG_VARIANT | iverilog BROKEN | breaks dcosim |
| F6 | all OK | verilator SHADOWED | verilator BROKEN | breaks ngveri |
| F7 | all OK | all OK | all OK | all pass |
| F8 | flags codemodel_dir, ivlng, ghdl_cm, nghdl_release | ngspice-nghdl WRONG_VARIANT | ngspice-nghdl BROKEN | breaks nghdl, dcosim, ngveri |
| F9 | all OK | all OK | all OK | all pass |
| F10 | flags verilator | verilator MISSING | verilator MISSING | breaks ngveri |
| F11 | all OK | ngspice-nghdl BROKEN | ngspice-nghdl BROKEN | breaks dcosim |
| F12 | flags ghdl_cm | ngspice-nghdl BROKEN | ngspice-nghdl BROKEN | breaks nghdl |
| F13 | all OK | python-pyqt6 BROKEN | python-pyqt6 BROKEN | breaks gui |
| F14 | all OK | all OK | all OK | all pass |
| F15 | flags make | make MISSING | make MISSING, verilator BROKEN | breaks nghdl, ngveri |

## Messages of the checks that failed

- **F2 / ghdl**: this GHDL (mcode backend) cannot link objects with -Wl, which NGHDL needs for ghdlserver.o
- **F3 / ghdl**: this GHDL (mcode backend) cannot link objects with -Wl, which NGHDL needs for ghdlserver.o
- **F4 / ghdl**: ghdl -a failed (rc 3): /usr/lib/ghdl/llvm/ghdl1-llvm: error while loading shared libraries: libLLVM-18.so.18.1: cannot open shared object file: No such file or directory
- **F5 / icarus**: no libvvp shared library in /usr/lib/x86_64-linux-gnu: d_cosim needs Icarus built with --enable-libvvp
- **F6 / verilator**: verilator --cc failed (rc 1): %Error: Verilator 4.038 cannot build this model: eSim's NgVeri flags need Verilator 5 (emulated)
- **F8 / codemodels**: no code-model directory next to /usr/bin/ngspice
- **F11 / codemodels**: loading /home/esim/nghdl-simulator/install_dir/lib/ngspice/ivlng.so crashed with SIGBUS (the file is damaged or truncated)
- **F12 / codemodels**: ngspice could not load /home/esim/nghdl-simulator/install_dir/lib/ngspice/ghdl.cm: Error: Library /home/esim/nghdl-simulator/install_dir/lib/ngspice/ghdl.cm couldn't be loaded!
- **F13 / python**: the venv cannot import PyQt6.QtSvg: ModuleNotFoundError: No module named 'PyQt6.QtSvg'
- **F15 / verilator**: make is not installed; NgVeri builds the verilated model with make
