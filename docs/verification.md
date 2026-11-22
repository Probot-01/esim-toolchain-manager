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
| R1 | Install the external tools | PASS | `eval/install_matrix.py` (fresh containers): full profile from nothing on 24.04 and 26.04, analog from nothing, repairs | full from nothing: 24.04 exit 0 (6 min 7 s), 26.04 exit 0 (6 min 21 s), all 8 OK; repairs: 10 of 12 (F2, F6 manual by design); every rerun planned nothing |
| R2 | Update | PASS | `check-updates --refresh` and `update --dry-run` in the integration session (`eval/audit/integration.sh`); a real update with a newer and a too-new candidate in `eval/updates_real.py` (`docs/demo/updates.txt`); network loss (`functional.py` no-network-check-updates) | integration: exit 0, "6 up-to-date, 2 not-managed"; never past the tested maximum (unit tests and `updates_real.py`) |
| R3 | Configuration | PASS | `config show/apply/rollback` in the integration session; ConfErr-style mutations (`eval/mutations.py`) | apply restored the deleted `NGHDL_HOME`; rollback was byte-identical to the file before apply; mutations: see section 4 |
| R4 | Dependency check | PASS | detection evaluation, 3 runs x 17 cases (`eval/run_eval.sh`); held-out faults (`eval/eval_heldout.py`) | development set: esimtm caught 12 of 12, false alarms 0 of 5; eSim's doctor 5 of 12; held-out: esimtm 3 of 4, doctor 3 of 4 |
| R5 | UI with a log | PASS | every command with `--json` validated against `docs/json-schema.md` (`eval/audit/json_check.py`, scenario json-all); exit codes 0-4 each triggered for real (`functional.py`); `esimtm log` in the integration session | all JSON documents valid; exit 0, 1, 2, 3 and 4 each observed; every command and install step logged once |
| R6 | Prototype shows at least install + version check | PASS | the README quick start, run in fresh containers (`eval/fresh_clone.sh`) | the README's install and status steps ran as written; transcripts in `docs/demo/` |
| D-a | Design document | PASS | `docs/design.md`, reconciled with the code and results in this audit | |
| D-b | Code | PASS | `make test`: 471 passed; `make test-docker`: 18 passed; `make lint`: clean; `make cov`: 96% branch coverage of `src/esimtm` | |
| D-c | Run instructions | PASS | README commands run in fresh 24.04 and 26.04 containers | `docs/demo/fresh-clone.txt`, `docs/demo/fresh-clone-26.04.txt` |
| D-d | Video (optional) | PARTIAL | a script (`docs/video-script.md`) and a prepared container (`make video-demo`) exist | not recorded: recording is the author's step |
| S | Private repository shared with `Eyantra698Sumanto` | BLOCKED | needs the repository owner | the author does this; the submission email is sent |

## 2. Plan commitments

| # | Commitment | Status | How it was checked | Result |
|---|---|---|---|---|
| C1 | Probe-only state, nothing stored | PASS | fault F10 (Verilator removed after install) | esimtm caught F10; B1, which reads a state file written at install time, missed it |
| C2 | Manifest keyed by eSim version and Ubuntu release, with a tested maximum | PASS | F7 (KiCad 10, breaks nothing); `check-updates` | F7: TOO_NEW warning, no false alarm; `update` never passes the tested maximum |
| C3 | Plan-then-apply, dependency-ordered, dry-run | PASS | install matrix: second install of every run | every second install planned nothing; every action logged exactly once |
| C4 | Per-flow readiness with the reason | PARTIAL | per-flow agreement with the oracle (`eval/results/dev.md`) | esimtm: 51 broken flows predicted, 0 missed, 24 false alarms over the working flows (per-tool granularity, section 7); eSim's doctor: 33 / 18 / 15 |
| C5 | Use-emulating checks | PASS | Gate 7 (`make gate7`); ablation "no checks, no gap rules" | Gate 7: every matching check fails on its fault and passes on H0, H1 and the harmless faults, rerun unchanged in this audit; without checks and gap rules esimtm falls to 5 of 12 |
| C6 | Fill eSim doctor gaps G1-G7 | PASS | `docs/doctor-gaps.md`, one fault per gap | each gap reproduced by a fault and reported by esimtm |
| C7 | The evaluation: oracle, faults, baselines, ablations, held-out | PASS | sections 3 and 4 | |
| H1 | Provenance and shadowing | PASS | F2 (`/usr/local/bin/ghdl`); ablation "no provenance" | F2 caught (WRONG_VARIANT, SHADOWED in `also`); without provenance 11 of 12 |
| H2 | Config snapshot and rollback | PASS | byte-identical restore test with odd bytes (CRLF, no final newline, UTF-8, mode 0640); a real crash mid-write (`os._exit`); integration session | old file intact after the crash; rollback byte-identical |
| H3 | `--json` and stable exit codes | PASS | json-all scenario (every command, real containers); golden JSON of `status` and `doctor` for 5 machines and of plans for 15 | valid for every command; exit codes as documented |
| H4 | ConfErr-style config.ini mutations | PASS (built in this audit) | `eval/mutations.py`, 33 mutations generated from the real file | see section 4 |

## 3. Evaluation rules

| Rule | Status | How it was checked |
|---|---|---|
| Oracle = eSim's real flows, never esimtm or the doctor | PASS | `eval/oracle*.{sh,py}` never import or run esimtm and never call `ToolchainCheck` or `--doctor` (grep; esimtm appears only in docstrings saying so); the oracle runs eSim's own code and examples from a read-only pristine checkout |
| Leakage: no shared inputs between checks and oracle | PASS | none of the 6 files in `src/esimtm/verify/data/` has the SHA-256 of any of the 8309 files in the pinned eSim tree the oracle reads, or of the oracle's own scripts |
| Baselines B0, B1, B2 | PASS | `eval/baselines/`; B1 cites the 2025 tool's file:line for each rule |
| Ablations only in the evaluation | PASS | no ablation switch in `src/` (grep); `eval/ablations.py` patches at run time |
| Counts, not percentages; 3 runs | PASS | `eval/results/dev.md` |
| Checks frozen before the evaluation | PASS | `git diff checks-frozen HEAD -- src/esimtm/verify src/esimtm/probes.py src/esimtm/classifier.py`: only the refactor logged in `docs/check-changes.md`; Gate 7 rerun after every logged change |
| Version comparison agrees with real dpkg | PASS | `eval/dpkg_differential.py`: the committed 5000 pairs regenerated byte-identical, and 5000 fresh pairs (seed 777) also agree 5000/5000 |
| Numbers reproduce | PASS | `eval/run_eval.sh` and `eval/eval_heldout.py` rerun in full in this audit (51 + 6 fresh containers): the detection, per-flow and held-out tables came out identical |

## 4. Results

**Detection on the development set** (`eval/results/dev.md`). 17 cases: 12
real eSim failure modes that break at least one flow, and 5 that break none
(the healthy machine, a harmless extra ngspice, KiCad 10, a stale
`eSim_HOME`, an old library-table row). Every checker ran 3 times on every
case, each run in a fresh container, scored against the oracle. No case gave
different results across runs.

| Checker | Caught (of 12) | Vague | Missed | False alarms (of 5) |
|---|---|---|---|---|
| B0 naive: `which` + `--version` + minimum | 4 of 12 | 1 | 7 | 5 of 5 |
| B1 the 2025 eSim Tool Manager's rules | 1 of 12 | 0 | 11 | 0 of 5 |
| B2 eSim's own `esim --doctor` | 5 of 12 | 1 | 6 | 0 of 5 |
| **esimtm `status --deep`** | **12 of 12** | **0** | **0** | **0 of 5** |
| esimtm `status` (no use-emulating checks) | 12 of 12 | 0 | 0 | 0 of 5 |

*Caught* means the culprit tool was flagged with the right cause; *vague*
means something else was flagged. Ablations: without the doctor-gap rules
11 of 12; without the gap rules and the checks
5 of 12; without provenance
11 of 12; with eSim's doctor fed in
12 of 12.

**Held-out faults** (6 faults built from public eSim bug reports after the
checks were frozen; 4 can be scored): esimtm caught 3 of 4, with
0 of 1 false alarms; eSim's doctor caught 3 of 4. The miss (HO5, a missing
`hdlparse` in eSim's venv) is a real gap; see Limitations.

**Generated config faults** (`eval/results/mutations.md`, plan H4, built
during the final audit). 33 mutations of `~/.nghdl/config.ini`
were generated mechanically from the real file (delete, misspell or
re-point each key; delete or misspell each section; empty, missing or
unparseable file). 27 of them break a flow and 6 break nothing. Before
the audit, esimtm detected 9 of 27 and eSim's doctor 16
(`eval/results/mutations-before-fix.md`). That led to the fix (config
problems now block flows). After it, esimtm detects
26 of 27, 20 of them naming the config key, with
0 false alarms. Because the fix was prompted by this set, the
after-fix count is not an unbiased measure.

**Per-flow readiness vs the oracle** (17 cases x 3 runs x 6 flows): esimtm
predicted 51 of the 51 broken flows as not ready and missed
0, but also called 24 working flows not ready. eSim's doctor predicted 33
broken flows, missed 18, and called 15 working flows not ready.

**Repair.** `install --profile full --yes` repaired 10 of the 12
flow-breaking faults (the oracle passes every flow afterwards). The other
two, F2 and F6, are left as manual steps on purpose: the culprit is a file no
package owns, which esimtm never deletes. Every second install planned nothing.

**From nothing.** The `full` profile, next to a downloaded eSim 2.6 tree, on
an empty Ubuntu 24.04 container: install exit 0 in 6 min 7 s, all 8 OK, rerun
nothing to do. On 26.04: exit 0 in 6 min 21 s, all 8 OK. Then `esimtm config apply`
(writes `~/.esim/config.ini`, which eSim's own installer would have written).
Afterwards, on both releases: eSim's own doctor exits 0; the oracle's simulation, nghdl, dcosim, kicad flows pass; eSim's NgVeri pipeline, run on the tree, exits 0; the oracle's NgVeri and GUI flows are not judged here, because they find eSim only through the launcher that eSim's own installer creates.

**Everything else.** 28 of 28 failure-mode scenarios of the real CLI
pass (`eval/audit/functional.md`): bad and missing manifests, a dependency
cycle, an unwritable log directory, a corrupt log, corrupt and missing
config files, no terminal, root, a held dpkg lock, no network, Ctrl-C during
install, low disk space for eSim's build, and `--json` for every command.
All of `make test` (471 tests) and `make test-docker` (18) pass, with 96%
branch coverage. Gate 3 matched 88 of 88 written-down tool states, Gate 7
was unchanged, and the version comparison agrees with real
`dpkg --compare-versions` on 5000 + 5000 random pairs. On a healthy machine
the median of 5 runs was 0.8 s for `status` and 1.82 s for
`status --deep`.

## 5. Failure modes of the real CLI

`python3 eval/audit/functional.py`: each scenario is a fresh container
running one real command line; the full table is
`eval/audit/functional.md`.

| Scenario | What | Expected exit | Got | Result |
|---|---|---|---|---|
| status-healthy | status on a working eSim 2.6 | 0 | 0 | PASS |
| status-broken | status on fault F3 (mcode GHDL) | 1 | 1 | PASS |
| bad-profile | plan with an unknown profile | 2 | 2 | PASS |
| unknown-command | an unknown subcommand | 2 | 2 | PASS |
| missing-manifest | --manifest pointing nowhere | 2 | 2 | PASS |
| corrupt-manifest | --manifest with broken TOML | 2 | 2 | PASS |
| cycle-manifest | --manifest with a dependency cycle | 2 | 2 | PASS |
| unwritable-log | ESIMTM_HOME that cannot be written | 0 | 0 | PASS |
| corrupt-log | actions.jsonl with a garbage line | 0 | 0 | PASS |
| log-bad-tail | log --tail 0 | 2 | 2 | PASS |
| corrupt-nghdl-config | status with ~/.nghdl/config.ini made garbage | 0/1 | 1 | PASS |
| corrupt-nghdl-config-show | config show with ~/.nghdl/config.ini made garbage | 1 | 1 | PASS |
| missing-nghdl-config | status with ~/.nghdl/config.ini deleted | 1 | 1 | PASS |
| missing-nghdl-config-apply | config apply --yes with ~/.nghdl/config.ini deleted | 0/1 | 0 | PASS |
| no-tty-no-yes | install without a terminal and without --yes | 4 | 4 | PASS |
| root-refused | install as root | 4 | 4 | PASS |
| root-allowed-dry-run | install --allow-root --dry-run as root | 0 | 0 | PASS |
| repair-f3 | install repairs F3 | 0 | 0 | PASS |
| dpkg-lock-held | install while another process holds the dpkg lock | 3 | 3 | PASS |
| no-network-install | install with no network (needs a download) | 3 | 3 | PASS |
| no-network-check-updates | check-updates --refresh with no network | 0/1/3 | 0 | PASS |
| ctrl-c-rollback | Ctrl-C while install waits on apt, after a config edit (F8) | 0/1/3/130 | 0 | PASS |
| low-disk-delegate | eSim's installer refused when HOME has under 2 GB free | 3 | 3 | PASS |
| verify-healthy | verify on a working install | 0 | 0 | PASS |
| verify-broken | verify on F13 | 1 | 1 | PASS |
| deep-broken | status --deep on F11 (truncated ivlng) | 1 | 1 | PASS |
| arch-note | status reports the platform | 0 | 0 | PASS |
| json-all | --json output of every command against docs/json-schema.md | 0 | 0 | PASS |

## 6. One session, every command

`bash eval/audit/integration.sh` runs every command in one container, in the
order a user would, on fault F8, with the oracle at the end. Log:
`eval/audit/integration.log`.

| Step | Exit |
|---|---|
| `esimtm status` | 1 |
| `esimtm doctor` | 1 |
| `esimtm plan --profile full` | 0 |
| `esimtm install --profile full --yes` | 0 |
| `esimtm status --deep` | 0 |
| `esimtm verify` | 0 |
| `esimtm config show` | 0 |
| `esimtm config apply --dry-run` | 0 |
| `esimtm config apply --yes` | 0 |
| `esimtm config rollback --yes` | 0 |
| `esimtm config apply --yes` | 0 |
| `esimtm check-updates --refresh` | 0 |
| `esimtm update --dry-run` | 0 |
| `esimtm --json status --deep | json_check.py status` | 0 |
| `esimtm log --tail 8` | 0 |

After `config apply`, `config rollback` restored a file byte-identical to the one before the apply. The `--json status --deep` document passed the schema check. The oracle at the end: simulation pass, dcosim pass, kicad pass, gui pass, nghdl pass, ngveri pass.

## 7. What could not be verified, and known shortfalls

- **F2 and F6 stay manual by design.** esimtm never deletes a file that no
  package owns. So a stray `/usr/local/bin/ghdl` or Verilator 4 is reported
  with the exact path to remove, and left in place.
- **eSim's pip packages in an existing venv are not checked.** A new venv
  gets them, but a venv that lost `hdlparse` is reported OK: that is the
  held-out miss HO5. The venv check imports PyQt6 only, and it was frozen
  before the held-out run.
- **Flow readiness is per tool.** A defect in one part of a tool (a damaged
  `ivlng.so`) marks every flow that uses the tool as not ready. That is
  where the per-flow false alarms come from.
- **One config mutation is still missed**: `[COSIM] IVERILOG_LIB` pointing
  nowhere breaks d_cosim, through a path the cited eSim resolver does not
  show. It was not traced further.
- **After installing next to a downloaded eSim tree, run `esimtm config
  apply`.** `install` does not write `~/.esim/config.ini`. `status` reports
  NgVeri blocked until the file exists, and `config apply` writes it.
- **Ubuntu 24.04 is the main target.** 26.04 is installed and tested from an
  empty image. 23.04 and 25.04 are detect-only, and other Linux systems are
  read-only, as is macOS. Install is refused on non-x86_64, and esimtm
  refuses to run on Windows. These refusals were checked by unit tests only,
  because no such machine with Python 3.11 was available.
- **The KiCad GUI is not exercised**: only `kicad-cli` netlist export.
- **The checks are small**: each tool is used on a tiny input.
- **Rollback covers config edits, not apt**: installed packages stay
  installed after a failure, as with apt itself.
- **Same-author evaluation**: the faults, the held-out set, the mutation
  operators and the tool share an author. Some faults are emulated (F6's
  Verilator 4 is a shim), and the held-out faults are reconstructions of
  their reports. The oracle runs once per fresh container: a second NgVeri
  build blocks on an eSim dialog.
- **The optional video is not recorded**, and sharing the repository with the reviewer is the author's step.
