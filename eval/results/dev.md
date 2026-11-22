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
| F1 | 0 | 127 s | all OK | nothing to do | all flows pass |
| F2 | 1 | 1 s | ghdl WRONG_VARIANT | nothing to do | still broken: nghdl |
| F3 | 0 | 13 s | all OK | nothing to do | all flows pass |
| F4 | 0 | 15 s | all OK | nothing to do | all flows pass |
| F5 | 0 | 121 s | all OK | nothing to do | all flows pass |
| F6 | 1 | 1 s | verilator SHADOWED | nothing to do | still broken: ngveri |
| F8 | 0 | 4 s | all OK | nothing to do | all flows pass |
| F10 | 0 | 12 s | all OK | nothing to do | all flows pass |
| F11 | 0 | 122 s | all OK | nothing to do | all flows pass |
| F12 | 0 | 126 s | all OK | nothing to do | all flows pass |
| F13 | 0 | 11 s | all OK | nothing to do | all flows pass |
| F15 | 0 | 12 s | all OK | nothing to do | all flows pass |

Without the flag, F2 and F6 are not repaired on purpose: the culprit is a file no
package owns (`/usr/local/bin/ghdl`, `/usr/local/bin/verilator`). esimtm names it
as a manual step and never deletes it (planner, D13), so install exits 1 and the
flow stays broken until the user moves the file.

## Repair with `--quarantine-unowned` (F2, F6), then `quarantine restore`

| Fault | install exit | oracle after | rerun | restore exit | after restore |
|---|---|---|---|---|---|
| F2 | 0 | all flows pass | nothing to do | 0 | fault back: the fault's own checks exit 0, ghdl BROKEN |
| F6 | 0 | all flows pass | nothing to do | 0 | fault back: the fault's own checks exit 0, verilator BROKEN |

Repaired (the oracle passes every flow afterwards): 10 of 12 without the flag; 12 of 12 with `--quarantine-unowned`, which moves the unowned file aside instead of deleting it (`esimtm quarantine restore` puts it back byte-identical).

After restore the fault is judged by the fault script's own closing checks
and `status --deep`, not by a second oracle run: in one container a second
oracle run fails nghdl and ngveri even on a healthy machine (control run).

## Runtime (healthy full-24.04, 5 runs each)

- `esimtm status`: median 0.83 s (runs: [0.89, 0.71, 0.83, 0.75, 1.11])
- `esimtm status --deep`: median 1.63 s (runs: [1.63, 1.63, 1.58, 1.68, 1.58])

## Held-out set

**Not run yet.** The held-out faults are written separately (T10.1), only after
Gate 7, by someone who has not seen esimtm's checks. Their results will go here,
kept apart from the development set above.
