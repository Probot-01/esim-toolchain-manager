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
| R1 | Install the external tools | PASS | `eval/install_matrix.py` (fresh containers): full profile from nothing on 24.04 and 26.04, analog from nothing, repairs | full from nothing: 24.04 exit 0 (5 min 24 s), 26.04 exit 0 (5 min 47 s), all 8 OK, `~/.esim/config.ini` written by install; repairs: 10 of 12 by default (F2, F6 manual by design), 12 of 12 with `--quarantine-unowned`; every rerun planned nothing |
| R2 | Update | PASS | `check-updates --refresh` and `update --dry-run` in the integration session (`eval/audit/integration.sh`); a real update with a newer and a too-new candidate in `eval/updates_real.py` (`docs/demo/updates.txt`); network loss (`functional.py` no-network-check-updates) | integration: exit 0, "6 up-to-date, 2 not-managed"; never past the tested maximum (unit tests and `updates_real.py`) |
| R3 | Configuration | PASS | `config show/apply/rollback` in the integration session; ConfErr-style mutations (`eval/mutations.py`) | apply restored the deleted `NGHDL_HOME`; rollback was byte-identical to the file before apply; mutations: see section 4 |
| R4 | Dependency check | PASS | detection evaluation, 3 runs x 17 cases (`eval/run_eval.sh`); held-out faults (`eval/eval_heldout.py`) | development set: esimtm caught 12 of 12, false alarms 0 of 5; eSim's doctor 5 of 12; held-out: esimtm 3 of 4 at the held-out run, 4 of 4 after the check change (not a held-out number); doctor 3 of 4 |
| R5 | UI with a log | PASS | every command with `--json` validated against `docs/json-schema.md` (`eval/audit/json_check.py`, scenario json-all); exit codes 0-4 each triggered for real (`functional.py`); `esimtm log` in the integration session | all JSON documents valid; exit 0, 1, 2, 3 and 4 each observed; every command and install step logged once |
| R6 | Prototype shows at least install + version check | PASS | the README quick start, run in fresh containers (`eval/fresh_clone.sh`) | the README's install and status steps ran as written; transcripts in `docs/demo/` |
| D-a | Design document | PASS | `docs/design.md`, reconciled with the code and results in this audit | |
| D-b | Code | PASS | `make test`: 551 passed; `make test-docker`: 18 passed; `make lint`: clean; `make ci-clean` (the ubuntu CI job in clean python:3.11 and 3.12 containers): passed; `make cov`: 92% branch coverage of `src/esimtm` (the Windows-only paths, the real registry and 7-Zip extraction, cannot run on Linux) | |
| D-c | Run instructions | PASS | README commands run in fresh 24.04 and 26.04 containers | `docs/demo/fresh-clone.txt`, `docs/demo/fresh-clone-26.04.txt` |
| D-d | Video (optional) | PARTIAL | a script (`dev-notes/video-script.md`) and a prepared container (`make video-demo`) exist | not recorded: recording is the author's step |
| S | Private repository shared with `Eyantra698Sumanto` | BLOCKED | needs the repository owner | the author does this; the submission email is sent |

## 2. Plan commitments

| # | Commitment | Status | How it was checked | Result |
|---|---|---|---|---|
| C1 | Probe-only state, nothing stored | PASS | fault F10 (Verilator removed after install) | esimtm caught F10; B1, which reads a state file written at install time, missed it |
| C2 | Manifest keyed by eSim version and Ubuntu release, with a tested maximum | PASS | F7 (KiCad 10, breaks nothing); `check-updates` | F7: TOO_NEW warning, no false alarm; `update` never passes the tested maximum |
| C3 | Plan-then-apply, dependency-ordered, dry-run | PASS | install matrix: second install of every run | every second install planned nothing; every action logged exactly once |
| C4 | Per-flow readiness with the reason | PASS | per-flow agreement with the oracle (`eval/results/dev.md`), 17 cases x 3 runs x 6 flows | per component (final audit): 51 broken flows predicted, 0 missed, 0 false alarms (per tool it was 51 / 0 / 24); eSim's doctor: 30 / 21 / 9. The component map was made knowing the 24 cases |
| C5 | Use-emulating checks | PASS | Gate 7 (`make gate7`), rerun after every logged check change; ablation "no checks, no gap rules" | every matching check fails on its fault and passes on H0, H1 and the harmless faults; verdicts unchanged by the probe change (`eval/results/before-check-change/gate7-results.md`) and by the kicad check's throwaway `KICAD_CONFIG_HOME` (`docs/check-changes.md`); without checks and gap rules esimtm falls to 5 of 12 |
| C6 | Fill eSim doctor gaps G1-G7 | PASS | `docs/doctor-gaps.md`, one fault per gap | each gap reproduced by a fault and reported by esimtm |
| C7 | The evaluation: oracle, faults, baselines, ablations, held-out | PASS | sections 3 and 4 | |
| H1 | Provenance and shadowing | PASS | F2 (`/usr/local/bin/ghdl`); ablation "no provenance" | F2 caught (WRONG_VARIANT, SHADOWED in `also`); without provenance 11 of 12 |
| H2 | Config snapshot and rollback | PASS | byte-identical restore test with odd bytes (CRLF, no final newline, UTF-8, mode 0640); a real crash mid-write (`os._exit`); integration session | old file intact after the crash; rollback byte-identical |
| H3 | `--json` and stable exit codes | PASS | json-all scenario (every command, real containers); golden JSON of `status` and `doctor` for 5 machines and of plans for 15 | valid for every command; exit codes as documented |
| H4 | ConfErr-style config.ini mutations | PASS (built in this audit) | `eval/mutations.py`, 33 mutations generated from the real file | 26 break a flow, 7 break nothing; esimtm detects 26 (20 naming the config key), 0 false alarms; see section 4 for the first runs |

## 2a. Windows (D21)

CI run green at 6f5bd2b (`windows-support`, merged into `final`), as reported
by the repository owner from the Actions tab: the four Ubuntu jobs (Python
3.11-3.14), `windows-unit` (3.11 and 3.12) and `windows-integration` on
GitHub Actions `windows-latest`. I could not read the Actions tab myself, so the
rows below cite what each job runs (`.github/workflows/ci.yml`), not numbers
from its log. The earlier red runs on that branch, and what each fixed, are in
`docs/windows-notes.md`.

| What | Status | Where it was really tested | Result |
|---|---|---|---|
| eSim's Windows layout understood | PASS | read from eSim's `windows/` at the pinned commit | `docs/windows-notes.md`, with file:line citations |
| Platform detection (Windows 10/11 x64, admin) | PASS | unit tests; a real Windows 11 host | host: "Windows 11 (build 26200), AMD64, support: install" |
| status, doctor, verify, config show, check-updates (read-only) | PASS | a real Windows 11 host with Python 3.13, no eSim installed (`docs/demo/windows-host.txt`) | every command ran; tools correctly MISSING, the host's own mingw gcc and make found on PATH; Windows advice, never apt |
| Probes, classification, flow availability on an eSim tree | PASS (fakes) | `tests/test_windows.py` on fake Windows machines (full install, Compact install, venv without hdlparse) | full install all OK; Compact install: d_cosim, NGHDL and NgVeri "not available", not broken |
| `install --profile analog` from eSim's pins (download, SHA-256, staged swap) | PASS (CI) | `windows-integration` on `windows-latest`, against FOSSEE/eSim at the pinned commit; unit tests (hash mismatch refused, HTTPS only, a failed extract leaves the target, no write access refused, 403 then a SHA-checked mirror, 5xx retried, a local write error not retried) | green at 6f5bd2b. An earlier run's log (pasted by the owner) showed KiCad 9.0.3 and ngspice 45.2 downloaded, verified and staged, the RC check at 3.1606 V at 1 ms and the KiCad netlist export passing; it then failed on a bug, since fixed (the official ngspice was marked BROKEN by the code-model check) |
| A second `install` is a no-op; `status --deep`; `verify` | PASS (CI) | `windows-integration` steps | green at 6f5bd2b |
| `config apply/rollback` (HKCU\Environment) | PASS (CI) | unit tests with a fake registry; `windows-integration` sets a stale user override, applies, rolls back | green at 6f5bd2b |
| CI on windows-latest (unit tests on Python 3.11 and 3.12; integration) | PASS | `.github/workflows/ci.yml` | green at 6f5bd2b, as reported by the owner |
| A real install on a Windows machine other than a CI runner | not done | by rule: nothing is installed on the owner's Windows host | the CI runner is a fresh Windows Server image, not Windows 10/11 desktop |

## 2b. Added after the audit (D22, D23)

| What | Status | Where it was really tested | Result |
|---|---|---|---|
| `install --quarantine-unowned` (F2, F6) | PASS | `tests/test_quarantine.py` (28 tests: candidates, plans, move and restore byte-identical with mode, symlinks moved as links, refusals: package-owned, a link into a package, a directory, a missing file, a failed sudo move, restore over a new file, a file changed in quarantine, no terminal); real containers via `eval/run_eval.sh` | F2 and F6: install exit 0, the oracle passes every flow, the rerun plans nothing; after `quarantine restore` the fault's own closing checks pass again and `status --deep` reports ghdl / verilator BROKEN (`eval/results/dev.md`) |
| Judging the restore by a second oracle run | not used | `eval/oracle_twice_control.sh` | the oracle run twice in one healthy container: the second run fails nghdl and ngveri (`eval/results/raw/oracle-twice-control.log`), so a restore is judged by the fault's own checks instead |
| `--gui`: the optional `kicad-gui` check | PASS | `tests/test_kicad_gui.py` (10 tests); real containers via `eval/kicad_gui_real.sh` | H0 pass, F7 FAIL (KiCad 10 has no library table; first-run setup), F14 FAIL (eSim_Analog not found at `/usr/share/kicad/symbols`), skipped without Xvfb, the user's `~/.config/kicad` byte-identical (`eval/results/kicad-gui.md`) |
| The checks leave the user's KiCad settings alone | PASS (fixed) | a real run before the fix | every `kicad-cli` call rewrote `~/.config/kicad/9.0/kicad_common.json`; both KiCad checks now use a throwaway `KICAD_CONFIG_HOME`; Gate 7 rerun, verdicts identical |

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
| Numbers reproduce | PASS | `eval/run_eval.sh` and `eval/eval_heldout.py` rerun in full after every change in the final audit: the detection table never changed; the per-flow and held-out tables changed only where a fix changed them, each explained in section 4 |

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
5 of 12; without provenance 11 of 12; with eSim's
doctor fed in 12 of 12. This table is identical before and after the
final fixes.

**Per-flow readiness vs the oracle** (17 cases x 3 runs x 6 flows). esimtm
reports each flow as ready or not itself; the baselines report tools, so a
flow counts as predicted broken for them when a tool it needs is flagged.

| | broken, predicted broken | broken, predicted ready | ready, predicted broken | ready, predicted ready |
|---|---|---|---|---|
| esimtm, readiness per tool (before) | 51 | 0 | 24 | 231 |
| **esimtm, readiness per component (now)** | **51** | **0** | **0** | **255** |
| eSim's doctor | 30 | 21 | 9 | 246 |

On the held-out faults (one run each, every flow the oracle judged): before
the final fixes, 5 broken flows predicted, 2 missed and 1 false alarm; now 7,
0 and 0. The final fixes were made after these faults were seen, so the "now"
numbers are not held-out measurements.

**Held-out faults** (6 faults built from public eSim bug reports after the
checks were frozen; 4 can be scored). At the held-out run esimtm caught
3 of 4, with 0 of 1 false alarms, and eSim's doctor 3 of 4; the miss was HO5,
`hdlparse` missing from eSim's venv. The venv check was then extended to
catch it (`docs/check-changes.md`): esimtm now catches 4 of 4. That second number
is not a held-out measurement, because the fix was made after seeing HO5.

**Generated config faults** (`eval/results/mutations.md`, plan H4).
33 mutations of `~/.nghdl/config.ini`, generated mechanically from the
real file (delete, misspell or re-point each key; delete or misspell each
section; empty, missing or unparseable file).

| | breaking | harmless | esimtm detected | of which names the config | false alarms | eSim's doctor |
|---|---|---|---|---|---|---|
| first run | 27 | 6 | 9 | 0 | 0 | 16 |
| after the config fix | 27 | 6 | 26 | 20 | 0 | 16 |
| now | 26 | 7 | 26 | 20 | 0 | 16 |

The fixes were prompted by this set, so the later rows are not unbiased. The
last change is in the oracle, not in esimtm. The one remaining "miss", a
`[COSIM] IVERILOG_LIB` pointing nowhere, does not break d_cosim:
eSim skips such a value (`CosimConfig.iverilog_libdir()`, CC:319-338), and
eSim's own `test_dcosim_simulation.py` gives the same 7 passes with and
without it. The oracle had used the value as written; it now resolves it as
eSim does.

**Repair.** `install --profile full --yes` repaired 10 of the 12
flow-breaking faults (the oracle passes every flow afterwards). The other
two, F2 and F6, are left as manual steps by default: the culprit is a file no
package owns, which esimtm never deletes. With `--quarantine-unowned` it moves
that file aside and repairs them too, 12 of 12; after `quarantine restore` the
fault is back (its own closing checks pass and `status --deep` reports the tool
BROKEN again). Every second install planned nothing.

**From nothing.** The `full` profile, next to a downloaded eSim 2.6 tree, in
an empty container: Ubuntu 24.04 install exit 0 in 5 min 24 s, all 8 OK; 26.04 exit 0
in 5 min 47 s, all 8 OK; each rerun nothing to do. `install` wrote `~/.esim/config.ini` itself.
Afterwards, on both releases, eSim's own doctor exits 0, the oracle's
simulation, NGHDL, d_cosim and KiCad flows pass, and eSim's NgVeri pipeline,
run on the tree, exits 0. The oracle's NgVeri and GUI flows are not judged
there, because they find eSim only through the launcher eSim's own installer
creates.

**Everything else.** 28 of 28 failure-mode scenarios of the real CLI
pass (`eval/audit/functional.md`): bad and missing manifests, a dependency
cycle, an unwritable log directory, a corrupt log, corrupt and missing
config files, no terminal, root, a held dpkg lock, no network, Ctrl-C during
install, low disk space for eSim's build, and `--json` for every command.
`make test` (551 tests) and `make test-docker` (18) pass, with 92% branch
coverage. Gate 3 matched 88 of 88 written-down tool states; Gate 7 verdicts are
unchanged by every logged check change
(`docs/check-changes.md`). The version comparison agrees with real
`dpkg --compare-versions` on 5000 + 5000 random pairs. On a healthy machine
the median of 5 runs was 0.83 s for `status` and 1.63 s for
`status --deep`.

## 5. Failure modes of the real CLI

`python3 eval/audit/functional.py`: each scenario is a fresh container
running one real command line; the full table is `eval/audit/functional.md`.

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

After `config apply`, `config rollback` restored a file byte-identical to the one before the apply, and the `--json status --deep` document passed the schema check. The oracle at the end: simulation pass, dcosim pass, kicad pass, gui pass, nghdl pass, ngveri pass.

## 7. What could not be verified, and known shortfalls

- **F2 and F6 stay manual by design.** esimtm never deletes a file that no
  package owns. A stray `/usr/local/bin/ghdl` or Verilator 4 is reported
  with the exact path to remove, and left in place.
- **Ubuntu 24.04 is the main target.** 26.04 is installed and tested from an
  empty image. 23.04 and 25.04 are detect-only, and other Linux systems are
  read-only, as is macOS. Install is refused on non-x86_64 (a unit test only:
  no such machine was available).
- **Windows: esimtm does not build eSim's custom pieces.** It stages eSim's
  pinned files (the official ngspice, KiCad, Bleyer's Icarus, Python), so
  d_cosim and NGHDL stay unavailable unless eSim's own installer provided its
  custom ngspice and the libvvp Icarus. The HDL toolchain (MSYS2) is left to
  eSim's installer. The Verilator check is not run on Windows. A real Windows
  install was tested only on GitHub Actions runners, and the read-only
  commands on one Windows 11 host.
- **The KiCad editor is checked only on request** (`--gui`, D23): it opens a
  schematic and resolves eSim's library files; KiCad's parse errors are not
  visible to it (`eval/results/kicad-gui.md`).
- **The checks are small**: each tool is used on a tiny input.
- **Rollback covers config edits, not apt**: installed packages stay
  installed after a failure, as with apt itself.
- **Same-author evaluation**: the faults, the held-out set, the mutation
  operators and the tool share an author. The final fixes were prompted by
  the held-out and mutation results, so the numbers after them are not
  unbiased measurements; the earlier results are kept next to them. Some
  faults are emulated (F6's Verilator 4 is a shim), and the held-out faults
  are reconstructions of their reports.
- **The oracle runs once per fresh container** (a second NgVeri build blocks
  on an eSim dialog), and it reaches NgVeri and the GUI only through eSim's
  launcher.
- **The optional video is not recorded**, and sharing the repository with the reviewer is the author's step.

