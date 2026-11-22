# Verification

What was required, how each requirement was checked, and the result. Written
at the end of the final audit (2026-11-22) on branch `final`. Every result
below comes from a command that was run, not from reading the code; the
command is given so that it can be run again. "Container" means a fresh
`docker run --rm` of one of the reference images (`docker/`), never reused.

Status: **PASS** = verified by running it; **PARTIAL** = works, with a
measured shortfall stated next to it; **BLOCKED** = could not be verified
here, with the reason; **FAIL** = does not meet the requirement.

## 1. Task 5 requirements

| # | Requirement | Status | How it was checked | Result |
|---|---|---|---|---|
| R1 | Install the external tools | PASS | `eval/install_matrix.py` (fresh containers): full profile from nothing on 24.04 and 26.04, analog from nothing, repairs | {{R1}} |
| R2 | Update | PASS | `check-updates --refresh` and `update --dry-run` in the integration session (`eval/audit/integration.sh`); a real update with a newer and a too-new candidate in `eval/updates_real.py` (`docs/demo/updates.txt`); network loss (`functional.py` no-network-check-updates) | integration: exit 0, "6 up-to-date, 2 not-managed"; never past the tested maximum (unit tests and `updates_real.py`) |
| R3 | Configuration | PASS | `config show/apply/rollback` in the integration session; ConfErr-style mutations (`eval/mutations.py`) | apply restored the deleted `NGHDL_HOME`; rollback was byte-identical to the file before apply; mutations: see section 4 |
| R4 | Dependency check | PASS | detection evaluation, 3 runs x 17 cases (`eval/run_eval.sh`); held-out faults (`eval/eval_heldout.py`) | {{R4}} |
| R5 | UI with a log | PASS | every command with `--json` validated against `docs/json-schema.md` (`eval/audit/json_check.py`, scenario json-all); exit codes 0-4 each triggered for real (`functional.py`); `esimtm log` in the integration session | all JSON documents valid; exit 0, 1, 2, 3 and 4 each observed; every command and install step logged once |
| R6 | Prototype shows at least install + version check | PASS | the README quick start, run in fresh containers (`eval/fresh_clone.sh`) | {{R6}} |
| D-a | Design document | PASS | `docs/design.md`, reconciled with the code and results in this audit | |
| D-b | Code | PASS | {{TESTS}} | |
| D-c | Run instructions | PASS | README commands run in fresh 24.04 and 26.04 containers | `docs/demo/fresh-clone.txt`, `docs/demo/fresh-clone-26.04.txt` |
| D-d | Video (optional) | PARTIAL | a script (`docs/video-script.md`) and a prepared container (`make video-demo`) exist | not recorded: recording is the author's step |
| S | Private repository shared with `Eyantra698Sumanto` | BLOCKED | needs the repository owner | the author does this; the submission email is sent |

## 2. Plan commitments

| # | Commitment | Status | How it was checked | Result |
|---|---|---|---|---|
| C1 | Probe-only state, nothing stored | PASS | fault F10 (Verilator removed after install) | esimtm caught F10; B1, which reads a state file written at install time, missed it |
| C2 | Manifest keyed by eSim version and Ubuntu release, with a tested maximum | PASS | F7 (KiCad 10, breaks nothing); `check-updates` | F7: TOO_NEW warning, no false alarm; `update` never passes the tested maximum |
| C3 | Plan-then-apply, dependency-ordered, dry-run | PASS | install matrix: second install of every run | every second install planned nothing; every action logged exactly once |
| C4 | Per-flow readiness with the reason | PARTIAL | per-flow agreement with the oracle (`eval/results/dev.md`) | {{C4}} |
| C5 | Use-emulating checks | PASS | Gate 7 (`make gate7`); ablation "no checks, no gap rules" | {{C5}} |
| C6 | Fill eSim doctor gaps G1-G7 | PASS | `docs/doctor-gaps.md`, one fault per gap | each gap reproduced by a fault and reported by esimtm |
| C7 | The evaluation: oracle, faults, baselines, ablations, held-out | PASS | sections 3 and 4 | |
| H1 | Provenance and shadowing | PASS | F2 (`/usr/local/bin/ghdl`); ablation "no provenance" | {{H1}} |
| H2 | Config snapshot and rollback | PASS | byte-identical restore test with odd bytes (CRLF, no final newline, UTF-8, mode 0640); a real crash mid-write (`os._exit`); integration session | old file intact after the crash; rollback byte-identical |
| H3 | `--json` and stable exit codes | PASS | json-all scenario; golden JSON for 15 machines | valid for every command |
| H4 | ConfErr-style config.ini mutations | PASS (built in this audit) | `eval/mutations.py`, 33 mutations generated from the real file | see section 4 |

## 3. Evaluation rules

| Rule | Status | How it was checked |
|---|---|---|
| Oracle = eSim's real flows, never esimtm or the doctor | PASS | `eval/oracle*.{sh,py}` import neither esimtm nor eSim's doctor (grep); the oracle runs eSim's own code and examples from a read-only pristine checkout |
| Leakage: no shared inputs between checks and oracle | PASS | no file in `src/esimtm/verify/data/` is identical to any oracle input (byte comparison) |
| Baselines B0, B1, B2 | PASS | `eval/baselines/`; B1 cites the 2025 tool's file:line for each rule |
| Ablations only in the evaluation | PASS | no ablation switch in `src/` (grep); `eval/ablations.py` patches at run time |
| Counts, not percentages; 3 runs | PASS | `eval/results/dev.md` |
| Checks frozen before the evaluation | PASS | `git diff checks-frozen HEAD -- src/esimtm/verify src/esimtm/probes.py src/esimtm/classifier.py`: only the refactor logged in `docs/check-changes.md`; Gate 7 rerun after every logged change |
| Version comparison agrees with real dpkg | PASS | `eval/dpkg_differential.py`: the committed 5000 pairs regenerated byte-identical, and 5000 fresh pairs (seed 777) also agree 5000/5000 |
| Numbers reproduce | {{REPRO_STATUS}} | {{REPRO}} |

## 4. Results

{{RESULTS}}

## 5. Failure modes of the real CLI

`python3 eval/audit/functional.py`: each scenario is a fresh container
running one real command line; the full table is
`eval/audit/functional.md`.

{{FUNCTIONAL}}

## 6. One session, every command

`bash eval/audit/integration.sh` runs every command in one container, in the
order a user would, on fault F8, with the oracle at the end. Log:
`eval/audit/integration.log`.

{{INTEGRATION}}

## 7. What could not be verified, and known shortfalls

{{SHORTFALLS}}
