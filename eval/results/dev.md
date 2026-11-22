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
| B0 naive (which + --version + min) | 4 of 12 | 7 | 1 | 5 of 5 | none |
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

## Per case

| Case | Oracle breaks | B0 | B1 | B2 | esimtm-deep | esimtm-status | deep-no-gaps | status-no-gaps | deep-no-provenance | deep-with-adapter |
|---|---|---|---|---|---|---|---|---|---|---|
| H0 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| H1 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F1 | simulation, nghdl, dcosim | caught | caught | caught | caught | caught | caught | caught | caught | caught |
| F2 | nghdl | vague | missed | missed | caught | caught | caught | missed | caught | caught |
| F3 | nghdl | vague | missed | missed | caught | caught | caught | missed | caught | caught |
| F4 | nghdl | vague | missed | missed | caught | caught | caught | missed | caught | caught |
| F5 | dcosim | missed | missed | caught | caught | caught | caught | caught | caught | caught |
| F6 | ngveri | caught | missed | missed | caught | caught | caught | missed | caught | caught |
| F7 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F8 | nghdl, dcosim, ngveri | vague | missed | vague | caught | caught | vague | vague | vague | caught |
| F9 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F10 | ngveri | caught | missed | caught | caught | caught | caught | caught | caught | caught |
| F11 | dcosim | vague | missed | missed | caught | caught | caught | missed | caught | caught |
| F12 | nghdl | vague | missed | caught | caught | caught | caught | caught | caught | caught |
| F13 | gui | vague | missed | missed | caught | caught | caught | missed | caught | caught |
| F14 | nothing | false alarm | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
| F15 | nghdl, ngveri | caught | missed | caught | caught | caught | caught | caught | caught | caught |

## What each checker said when it was not right

- **H0, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **H1, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **F2, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH
- **F3, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH
- **F4, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH
- **F7, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **F8, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH; ngspice-nghdl: ngspice-nghdl 42 is below the minimum 44
- **F8, B2 eSim's doctor** (vague): ngspice-nghdl: [codemodel_dir] ngspice code-model dir (lib/ngspice): <prefix>/lib/ngspice not found. fix: The resolved ngspice has no lib/ngspice code-mode
- **F8, full, no gap rules** (vague): ngspice-nghdl: check codemodels failed: no code-model directory next to /usr/bin/ngspice | also WRONG_VARIANT: eSim would run apt's ngspice (/usr/bin/ngspi
- **F8, no checks, no gap rules** (vague): ngspice-nghdl: eSim would run apt's ngspice (/usr/bin/ngspice, version 42), not eSim's NGHDL build: no ghdl.cm and no ivlng
- **F8, full, no provenance** (vague): ngspice-nghdl: no code-model directory next to /usr/bin/ngspice | also BROKEN: check codemodels failed: no code-model directory next to /usr/bin/ngspice
- **F9, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH
- **F11, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH
- **F12, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH
- **F13, B0 naive (which + --version + min)** (vague): iverilog: iverilog not on PATH
- **F14, B0 naive (which + --version + min)** (false alarm): iverilog: iverilog not on PATH

## Repair (esimtm install --profile full --yes, then the oracle)

| Fault | install exit | time | profile tools after | rerun | oracle after |
|---|---|---|---|---|---|
| F1 | 0 | 136 s | all OK | nothing to do | all flows pass |
| F2 | 1 | 0 s | ghdl WRONG_VARIANT | nothing to do | still broken: nghdl |
| F3 | 0 | 13 s | all OK | nothing to do | all flows pass |
| F4 | 0 | 13 s | all OK | nothing to do | all flows pass |
| F5 | 0 | 125 s | all OK | nothing to do | all flows pass |
| F6 | 1 | 1 s | verilator SHADOWED | nothing to do | still broken: ngveri |
| F8 | 0 | 4 s | all OK | nothing to do | all flows pass |
| F10 | 0 | 9 s | all OK | nothing to do | all flows pass |
| F11 | 0 | 144 s | all OK | nothing to do | all flows pass |
| F12 | 0 | 124 s | all OK | nothing to do | all flows pass |
| F13 | 0 | 18 s | all OK | nothing to do | all flows pass |
| F15 | 0 | 8 s | all OK | nothing to do | all flows pass |

F2 and F6 are not repaired on purpose: the culprit is a file no package owns
(`/usr/local/bin/ghdl`, `/usr/local/bin/verilator`). esimtm names it as a manual
step and never deletes it (planner, D13), so install exits 1 and the flow stays
broken until the user removes the file.

## Runtime (healthy full-24.04, 5 runs each)

- `esimtm status`: median 0.7 s (runs: [0.96, 0.65, 0.74, 0.62, 0.7])
- `esimtm status --deep`: median 1.52 s (runs: [1.52, 1.52, 1.55, 1.55, 1.47])

## Held-out set

**Not run yet.** The held-out faults are written separately (T10.1), only after
Gate 7, by someone who has not seen esimtm's checks. Their results will go here,
kept apart from the development set above.
