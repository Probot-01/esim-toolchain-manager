# Evaluation: development set

Written by `eval/eval_matrix.py` (rerun: `eval/run_eval.sh`).
3 runs of every case, each in a fresh `esimtm/full-24.04:d86c189`
container. Ground truth: the oracle
(`eval/oracle_truth.json`, eSim's real flows). Outcomes and their rules:
`eval/score.py`. A crash never counts as a detection.

The development set: 12 faults that break at least one flow (F1, F2, F3, F4, F5, F6, F8, F10, F11, F12, F13, F15) and 5 cases that break none (H0, H1, F7, F9, F14).

## Outcomes per checker

| Checker | caught (of 12) | vague | missed | false alarms (of 5) | flaky cases |
|---|---|---|---|---|---|
| B0 naive (which + --version + min) | 4 of 12 | 1 | 7 | 5 of 5 | none |
| B1 2025 tool (approximation) | 1 of 12 | 0 | 11 | 0 of 5 | none |
| B2 eSim's doctor | 5 of 12 | 1 | 6 | 0 of 5 | none |
| esimtm status --deep (full) | 12 of 12 | 0 | 0 | 0 of 5 | none |
| esimtm status (no checks) | 12 of 12 | 0 | 0 | 0 of 5 | none |
| full, no gap rules | 11 of 12 | 1 | 0 | 0 of 5 | none |
| no checks, no gap rules | 5 of 12 | 1 | 6 | 0 of 5 | none |
| full, no provenance | 11 of 12 | 1 | 0 | 0 of 5 | none |
| full, with the doctor adapter | 12 of 12 | 0 | 0 | 0 of 5 | none |

The doctor adapter never changes a state, by design (it is shown next to
esimtm's verdict). Measured: the full system's flagged tools and reasons were
identical with and without the adapter in 51 of 51 runs.

## Per-flow agreement with the oracle

A checker predicts a flow broken when it flags a tool the flow needs (manifest
`[flows]`). Counted over every case, run and oracle flow (17 cases x 3 runs x 6 flows):

| Checker | broken, predicted broken | broken, predicted ready (missed) | ready, predicted broken (false alarm) | ready, predicted ready |
|---|---|---|---|---|
| B0 naive (which + --version + min) | 30 | 21 | 42 | 213 |
| B1 2025 tool (approximation) | 9 | 42 | 0 | 255 |
| B2 eSim's doctor | 30 | 21 | 9 | 246 |
| esimtm status --deep (full) | 51 | 0 | 0 | 255 |
| esimtm status (no checks) | 51 | 0 | 0 | 255 |
| full, no gap rules | 51 | 0 | 0 | 255 |
| no checks, no gap rules | 33 | 18 | 0 | 255 |
| full, no provenance | 51 | 0 | 0 | 255 |
| full, with the doctor adapter | 51 | 0 | 0 | 255 |

esimtm status --deep, per flow:

| Flow | broken, predicted broken | missed | false alarm | ready, predicted ready |
|---|---|---|---|---|
| simulation | 3 | 0 | 0 | 48 |
| nghdl | 21 | 0 | 0 | 30 |
| dcosim | 12 | 0 | 0 | 39 |
| ngveri | 12 | 0 | 0 | 39 |
| kicad | 0 | 0 | 0 | 51 |
| gui | 3 | 0 | 0 | 48 |

## Per case

| Case | Oracle breaks | B0 | B1 | B2 | esimtm-deep | esimtm-status | deep-no-gaps | status-no-gaps | deep-no-provenance | deep-with-adapter |
|---|---|---|---|---|---|---|---|---|---|---|
| H0 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| H1 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F1 | simulation, nghdl, dcosim | caught | caught | caught | caught | caught | caught | caught | caught | caught |
| F2 | nghdl | missed | missed | missed | caught | caught | caught | missed | caught | caught |
| F3 | nghdl | missed | missed | missed | caught | caught | caught | missed | caught | caught |
| F4 | nghdl | missed | missed | missed | caught | caught | caught | missed | caught | caught |
| F5 | dcosim | missed | missed | caught | caught | caught | caught | caught | caught | caught |
| F6 | ngveri | caught | missed | missed | caught | caught | caught | missed | caught | caught |
| F7 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F8 | nghdl, dcosim, ngveri | vague | missed | vague | caught | caught | vague | vague | vague | caught |
| F9 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F10 | ngveri | caught | missed | caught | caught | caught | caught | caught | caught | caught |
| F11 | dcosim | missed | missed | missed | caught | caught | caught | missed | caught | caught |
| F12 | nghdl | missed | missed | caught | caught | caught | caught | caught | caught | caught |
| F13 | gui | missed | missed | missed | caught | caught | caught | missed | caught | caught |
| F14 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F15 | nghdl, ngveri | caught | missed | caught | caught | caught | caught | caught | caught | caught |

## What each checker said when it was not right

- **H0, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **H1, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **F7, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **F8, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH; ngspice-nghdl: ngspice-nghdl 42 is below the minimum 44
- **F8, B2 eSim's doctor** (vague): ngspice-nghdl: [codemodel_dir] ngspice code-model dir (lib/ngspice): <prefix>/lib/ngspice not found. fix: The resolved ngspice has no lib/ngspice code-mode
- **F8, full, no gap rules** (vague): nghdl-config: [NGHDL] NGHDL_HOME is not set: eSim runs the first ngspice on PATH, not its NGHDL build (CosimConfig.ngspice_binary); DIGITAL_MODEL, RELEASE; ngspice-nghdl: check codemodels failed: no code-model directory next to /usr/bin/ngspice | also WRONG_VARIANT: eSim would run apt's ngspice (/usr/bin/ngspi
- **F8, no checks, no gap rules** (vague): nghdl-config: [NGHDL] NGHDL_HOME is not set: eSim runs the first ngspice on PATH, not its NGHDL build (CosimConfig.ngspice_binary); DIGITAL_MODEL, RELEASE; ngspice-nghdl: eSim would run apt's ngspice (/usr/bin/ngspice, version 42), not eSim's NGHDL build: no ghdl.cm and no ivlng
- **F8, full, no provenance** (vague): nghdl-config: [NGHDL] NGHDL_HOME is not set: eSim runs the first ngspice on PATH, not its NGHDL build (CosimConfig.ngspice_binary); DIGITAL_MODEL, RELEASE; ngspice-nghdl: no code-model directory next to /usr/bin/ngspice | also BROKEN: check codemodels failed: no code-model directory next to /usr/bin/ngspice
- **F9, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **F14, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH

## Repair (esimtm install --profile full --yes, then the oracle)

| Fault | install exit | time | profile tools after | rerun | oracle after |
|---|---|---|---|---|---|
| F1 | 0 | 121 s | all OK | nothing to do | all flows pass |
| F2 | 1 | 1 s | ghdl WRONG_VARIANT | nothing to do | still broken: nghdl |
| F3 | 0 | 8 s | all OK | nothing to do | all flows pass |
| F4 | 0 | 12 s | all OK | nothing to do | all flows pass |
| F5 | 0 | 119 s | all OK | nothing to do | all flows pass |
| F6 | 1 | 1 s | verilator SHADOWED | nothing to do | still broken: ngveri |
| F8 | 0 | 3 s | all OK | nothing to do | all flows pass |
| F10 | 0 | 12 s | all OK | nothing to do | all flows pass |
| F11 | 0 | 129 s | all OK | nothing to do | all flows pass |
| F12 | 0 | 122 s | all OK | nothing to do | all flows pass |
| F13 | 0 | 9 s | all OK | nothing to do | all flows pass |
| F15 | 0 | 12 s | all OK | nothing to do | all flows pass |

F2 and F6 are not repaired on purpose: the culprit is a file no package owns
(`/usr/local/bin/ghdl`, `/usr/local/bin/verilator`). esimtm names it as a manual
step and never deletes it (planner, D13), so install exits 1 and the flow stays
broken until the user removes the file.

## Runtime (healthy full-24.04, 5 runs each)

- `esimtm status`: median 0.76 s (runs: [0.85, 0.76, 0.72, 0.83, 0.74])
- `esimtm status --deep`: median 1.66 s (runs: [1.95, 1.72, 1.54, 1.66, 1.49])

## Held-out set

6 faults, one run each, in fresh `esimtm/full-24.04:d86c189` containers (`eval/eval_heldout.py`).

**How they were chosen.** After the check code was frozen (git tag `checks-frozen`),
by the same author who wrote esimtm, from public reports of real eSim toolchain
failures (the URLs below), none already among F1-F15. Each report was turned into a
Linux fault script in `eval/faults/heldout/`, whose header says how closely it
follows the report. The culprit each checker must name was fixed in `eval/score.py`
before the first run. This is weaker than faults written by someone who never saw
esimtm, and is reported apart from the development set for that reason.

| Fault | Report | Oracle breaks | B0 naive (which + --version + min) | B1 2025 tool (approximation) | B2 eSim's doctor | esimtm status --deep (full) | esimtm status (no checks) | full, no gap rules | no checks, no gap rules | full, no provenance | full, with the doctor adapter |
|---|---|---|---|---|---|---|---|---|---|---|---|
| HO1: eSim reinstalled in a new location, but ~/.nghdl/config.ini still names the old tree. | https://github.com/FOSSEE/eSim/issues/229 | dcosim, nghdl, ngveri | missed | missed | caught | caught | caught | caught | caught | caught | caught |
| HO2: `ngspice` is not on PATH (the /usr/bin/ngspice link is gone); the build and the config stay. | https://forums.spoken-tutorial.org/question/1896/bash-ngspice-command-not-found/ | nothing | false alarm | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| HO3: The user cannot write to the temporary directory, so compilers cannot write their temp files. | https://github.com/FOSSEE/eSim/issues/261 | oracle could not run | no ground truth | no ground truth | no ground truth | no ground truth | no ground truth | no ground truth | no ground truth | no ground truth | no ground truth |
| HO4: No gcc on PATH (the gcc package removed; make and the rest of the toolchain stay). | https://github.com/FOSSEE/eSim/issues/648 | nghdl, ngveri | caught | missed | caught | caught | caught | caught | caught | caught | caught |
| HO5: hdlparse (eSim's Verilog port parser) missing from eSim's venv. | https://github.com/FOSSEE/eSim/pull/584 | ngveri | missed | missed | missed | caught | caught | caught | missed | caught | caught |
| HO6: GHDL is not installed at all (the NGHDL install stopped before its GHDL step). | https://forums.fossee.in/question/1462/ | nghdl | caught | missed | caught | caught | caught | caught | caught | caught | caught |

HO2 broke no oracle flow; they stay in the table, where any flag counts as a false alarm.

HO3: the oracle itself could not run (it needs a temporary directory too), so there is no ground truth and the case is left out of the totals. What each checker said is listed below.

Totals over the 4 held-out faults that break a flow:

| Checker | caught | vague | missed | false alarms |
|---|---|---|---|---|
| B0 naive (which + --version + min) | 2 of 4 | 0 | 2 | 1 of 1 |
| B1 2025 tool (approximation) | 0 of 4 | 0 | 4 | 1 of 1 |
| B2 eSim's doctor | 3 of 4 | 0 | 1 | 0 of 1 |
| esimtm status --deep (full) | 4 of 4 | 0 | 0 | 0 of 1 |
| esimtm status (no checks) | 4 of 4 | 0 | 0 | 0 of 1 |
| full, no gap rules | 4 of 4 | 0 | 0 | 0 of 1 |
| no checks, no gap rules | 3 of 4 | 0 | 1 | 0 of 1 |
| full, no provenance | 4 of 4 | 0 | 0 | 0 of 1 |
| full, with the doctor adapter | 4 of 4 | 0 | 0 | 0 of 1 |

### What esimtm (full) and eSim's doctor said

- **HO1, esimtm status --deep (full)** (caught): iverilog: iverilog not found (looked at: /home/esim/nghdl-simulator/iverilog/bin/iverilog, /home/esim/eSim/library/bin/iverilog/bin/iverilog, PATH (iverilog)); nghdl-config: [NGHDL] NGHDL_HOME = /home/esim/nghdl-simulator holds no install_dir/bin/ngspice | [NGHDL] DIGITAL_MODEL = /home/esim/nghdl-simulator/src/xspice/icm is not a di; ngspice-nghdl: eSim would run an ngspice that is not eSim's build (/usr/bin/ngspice, version 45), not eSim's NGHDL build: no ghdl.cm and no ivlng. eSim's NGHDL build is not in
- **HO1, B2 eSim's doctor** (caught): iverilog: [iverilog] iverilog (Icarus Verilog compiler): env/config/bundled/PATH. fix: Icarus Verilog not found. Ubuntu: re-run install-eSim.sh (it builds iverilog with l; ngspice-nghdl: [nghdl_release] nghdl release tree (icm build dir): /home/esim/nghdl-simulator/release/src/xspice/icm. fix: The nghdl-simulator build tree is missing, so NGHDL/
- **HO1, B0 naive (which + --version + min)** (missed): iverilog: iverilog not on PATH
- **HO2, esimtm status --deep (full)** (quiet): nothing flagged
- **HO2, B2 eSim's doctor** (quiet): nothing flagged
- **HO2, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH; ngspice-nghdl: ngspice not on PATH
- **HO3, esimtm status --deep (full)** (no ground truth): iverilog: check icarus failed: iverilog failed (rc 1): /home/esim/nghdl-simulator/iverilog/bin/iverilog: Error opening temporary file /tmp/ivrlg322651bc | also UNKNOWN_VE; ngspice-nghdl: check ngspice failed: ngspice batch run failed (rc 1): tmpfile(): Permission denied | also OK: found: /home/esim/nghdl-simulator/install_dir/bin/ngspice, 45 | a
- **HO3, B2 eSim's doctor** (no ground truth): nothing flagged
- **HO3, B0 naive (which + --version + min)** (no ground truth): iverilog: iverilog not on PATH
- **HO4, esimtm status --deep (full)** (caught): gcc: gcc not found (looked at: PATH (gcc)); ghdl: /usr/bin/ghdl cannot compile a one-line VHDL entity: /usr/bin/ghdl-gcc:error: installation problem: cc not found | also BROKEN: check ghdl failed: ghdl -a faile
- **HO4, B2 eSim's doctor** (caught): gcc: [gcc] gcc (C compiler for code models/ghdlserver): PATH. fix: Ubuntu: `sudo apt install gcc g++`. Windows: reinstall eSim with the HDL-toolchain component (MSYS
- **HO4, B0 naive (which + --version + min)** (caught): gcc: gcc not on PATH; iverilog: iverilog not on PATH
- **HO5, esimtm status --deep (full)** (caught): python-pyqt6: eSim's venv (/home/esim/.esim/env/bin/python3) cannot import hdlparse: ModuleNotFoundError: No module named 'hdlparse' | also BROKEN: check python failed: the v
- **HO5, B2 eSim's doctor** (missed): nothing flagged
- **HO5, B0 naive (which + --version + min)** (missed): iverilog: iverilog not on PATH
- **HO6, esimtm status --deep (full)** (caught): ghdl: ghdl not found (looked at: PATH (ghdl))
- **HO6, B2 eSim's doctor** (caught): ghdl: [ghdl] GHDL (VHDL compiler, llvm/gcc backend): PATH. fix: GHDL not found. Ubuntu: `sudo apt install ghdl-llvm` (NEVER the plain `ghdl` meta-package - it pulls t
- **HO6, B0 naive (which + --version + min)** (caught): ghdl: ghdl not on PATH; iverilog: iverilog not on PATH

### Sources

- HO1: https://github.com/FOSSEE/eSim/issues/229 (".nghdl folder does not get overwritten in eSim reinstall", eSim 2.3, Windows 10: NgVeri fails after installing to a new place) Emulation: partly. Linux equivalent of that report: the simulator build moves to a new home (as a reinstall elsewhere leaves it) and /usr/bin/ngspice is re-linked to it, while the old config.ini, which still points at ~/nghdl-simulator, is left in place.
- HO2: https://forums.spoken-tutorial.org/question/1896/bash-ngspice-command-not-found/ ("bash: ngspice: command not found", then missing plot_data_i.txt / plot_data_v.txt) Emulation: partly. Only the PATH entry is removed; eSim's NGHDL build and ~/.nghdl/config.ini are untouched, so eSim's own resolution (CosimConfig.py:94-98) can still find it.
- HO3: https://github.com/FOSSEE/eSim/issues/261 ("Permission Denied while writing to a tmp file in Windows 11": "cannot open '...\AppData\Local\Temp\ccVyZkFb.s' for writing: Permission denied" in the Make Verilator step) Emulation: yes. The Windows cause is not stated in the report; on Linux the same message comes from gcc when /tmp is not writable, which is what this does.
- HO4: https://github.com/FOSSEE/eSim/issues/648 ("the eSim.exe launcher fails to compile when no gcc is on PATH", Windows build) Emulation: partly. Linux equivalent: dpkg removes the `gcc` package (the /usr/bin/gcc link); make, g++ and the gcc-13 compiler driver under its versioned name remain.
- HO5: https://github.com/FOSSEE/eSim/pull/584 ("Fix Flatpak build issues ...": hdlparse does not compile on Python 3.12, so the Flatpak build ended up without it) Emulation: partly. The package is uninstalled from ~/.esim/env, as a failed pip install leaves it (install-eSim.sh only warns when a pip pin fails, IE:862-866).
- HO6: https://forums.fossee.in/question/1462/ ("unable to install eSim 2.0 on ubuntu 20.04": the NGHDL install fails with "E: Package 'gnat-5' has no installation candidate"). The forum was unreachable on 2026-11-22 (connection refused); the title and error text are from the search engine's copy of the page. Emulation: partly. Today's installer gets GHDL from apt; this removes every GHDL package.
