# esimtm

esimtm is an eSim-aware toolchain manager for [eSim](https://esim.fossee.in/)
2.6 on Ubuntu and Windows. It checks, installs, repairs, configures and updates the
external tools eSim needs: eSim's own ngspice build with its code models,
KiCad, GHDL, Verilator, Icarus Verilog with libvvp, make, gcc and eSim's PyQt6
environment. It was written for FOSSEE eSim Task 5.

## Why

eSim does not run "an ngspice" or "a GHDL"; it runs particular builds, found
in a particular order. It uses its own NGHDL ngspice (with `ghdl.cm` and
`ivlng`), which it locates through `~/.nghdl/config.ini`. It needs an Icarus
built with `libvvp`, and a GHDL whose backend can link with `-Wl,` (never
mcode). So a machine can pass `which` and `--version` checks and still fail
the moment a user simulates. eSim 2.6 ships its own doctor
(`esim --doctor`), but it misses several of these cases
([`docs/doctor-gaps.md`](docs/doctor-gaps.md)).

esimtm judges every tool the way eSim finds and uses it, and the claim is
measured: eSim's real flows, run headless, are the ground truth.

## Features

- **Check** (`status`): one state per tool, with the reason and the evidence
  (path, version, owning package, every other copy on PATH). The states are
  OK, MISSING, OUTDATED, TOO_NEW, WRONG_VARIANT, SHADOWED, BROKEN and
  UNKNOWN_VERSION.
- **Per-flow readiness**: can you run ngspice simulation, the Verilog
  Verifier, d_cosim, NgVeri, NGHDL, KiCad netlisting and the eSim GUI? Each
  answer comes with the tool or config key in the way.
- **Use each tool as eSim does** (`status --deep`, `verify`): an ngspice
  simulation checked against the exact answer, `ghdl.cm` and `ivlng` loaded
  in ngspice, the NGHDL `-Wl,` link, a Verilator build, an Icarus run with
  libvvp, a KiCad netlist export, the GUI imports. About 1.5 s in total.
  Optionally (`--gui`), open a schematic in KiCad's editor under Xvfb and
  check eSim's symbol libraries resolve.
- **Compare with eSim's own doctor** (`doctor`), side by side, with a next
  step for every problem.
- **Install or repair** a profile (`analog`, `digital`, `full`) from a
  dependency-ordered plan that is shown first. It uses apt and eSim's own
  `install-nghdl.sh`; Ctrl-C or a failed step rolls back this run's config
  edits. An unowned file shadowing a tool is never deleted; on request
  (`--quarantine-unowned`) it is moved aside, and `quarantine restore` puts
  it back.
- **Configure** eSim's paths: show both config files and the paths eSim will
  resolve, repair `~/.nghdl/config.ini`, and roll back any change from a
  snapshot.
- **Update** within the newest versions tested with eSim 2.6 only.
- **Log** every command and install step to a JSON Lines file. `--json`
  output with a schema ([`docs/json-schema.md`](docs/json-schema.md)) and
  stable exit codes.
- **Python standard library only**: nothing to `pip install` to run it
  (Ubuntu 24.04 blocks system `pip install`, PEP 668).

## How it works

```
manifest (manifests/esim-2.6.toml)   what eSim 2.6 needs, each value citing eSim's code
        |
esim_locator ── probes ── doctor_adapter      look: find eSim, run the probes, read eSim's doctor
        \        |        /
          classifier  ── flows                judge: one state per tool, then per eSim flow
              |                               (config.ini problems block flows too)
   status / doctor / verify (use-emulating checks)
              |
   planner ── executors (apt, eSim's installer, config edits) ── action log
```

- Every command goes through `runner.py`, the only place a subprocess is
  started (a test enforces this). Tests replay recorded output through the
  same interface.
- The manifest is data: tools, version ranges, the tested maximum, packages
  per Ubuntu release, profiles and flows. Each value cites the eSim file and
  line it comes from.
- Nothing is cached: every command looks at the machine again.

The full design, with the evaluation, is in [`docs/design.md`](docs/design.md),
and the decisions with their reasons are in [`docs/decisions.md`](docs/decisions.md).

## Tech stack

Python 3.11+ (standard library only at run time; `pytest`, `pytest-cov` and
`ruff` for development), Docker for the reference images and every system
test, Bash for the oracle and fault scripts.

## Requirements

- Ubuntu 24.04 (main target) or 26.04, x86_64, or Windows 10/11 x64
  (see [Windows](#windows) below). Ubuntu 23.04 and 25.04 are detect-only.
  Other Linux systems, macOS and non-x86_64 machines get read-only checks,
  and install is refused there with a reason.
- Python 3.11 or newer (24.04 has 3.12). On an older Python, esimtm prints
  that instead of a traceback.
- `sudo` rights for `install`, `update` and some repairs; esimtm asks first.
- Installing ngspice and Icarus needs an eSim 2.6 tree, because they are
  built by eSim's own installer. An installed eSim is found automatically;
  for a downloaded one, pass `--esim-home ~/eSim`.

## Install and quick start

On a fresh Ubuntu 24.04:

```sh
sudo apt-get update
sudo apt-get install -y git make python3 python3-venv
git clone https://github.com/Probot-01/esim-toolchain-manager.git
cd esim-toolchain-manager
make venv                      # .venv with esimtm and the test tools
. .venv/bin/activate
esimtm status                  # what is installed, and is it right for eSim?
esimtm plan --profile analog --esim-home ~/eSim     # what install would do
esimtm install --profile analog --esim-home ~/eSim  # do it (shows the plan, asks first)
esimtm status --deep           # use each tool the way eSim does
```

After these steps these flows are ready: ngspice simulation, Verilog Verifier, d_cosim (Icarus) co-simulation, NGHDL (GHDL) VHDL co-simulation, KiCad schematic to netlist. Not ready: NgVeri (Verilator) models, eSim GUI, which need eSim's venv (`python-pyqt6`, with `hdlparse` for NgVeri). That venv belongs to the `full` profile, so `status --deep` exits 1 until `install --profile full` adds it.

For a downloaded (not installed) eSim tree, `install` also writes
`~/.esim/config.ini` as eSim's own installer would, because NgVeri needs it.
The plan shows this, and the old file is snapshotted first.

These exact steps ran in fresh containers, with an eSim 2.6 tree at
`~/eSim`. The script passes `--yes` to `install`, because a container has no
terminal to confirm on. The transcripts are
[`docs/demo/fresh-clone.txt`](docs/demo/fresh-clone.txt) (Ubuntu 24.04) and
[`docs/demo/fresh-clone-26.04.txt`](docs/demo/fresh-clone-26.04.txt), made by
`eval/fresh_clone.sh`. Most of the few minutes is KiCad and eSim's simulator
build.

Without the venv, from the repository root:
`PYTHONPATH=src python3 -m esimtm status`.

## Windows

eSim 2.6 on Windows is a single bundled installer: one tree, by default
`C:\FOSSEE\eSim`, holding its own Python, its custom ngspice, the official
ngspice, KiCad 9, Icarus and, as an optional "HDL toolchain" component, MSYS2
with gcc, make, Verilator and GHDL. Every piece is pinned by URL and SHA-256 in
eSim's `windows/deps-manifest.json`. esimtm works with that layout, which is
described with citations in [`docs/windows-notes.md`](docs/windows-notes.md):

- `status`, `doctor` and `verify` find each tool where eSim's launcher and
  `CosimConfig` look. Flows that the install cannot run by its own design
  are reported as not available, not as broken: d_cosim and NGHDL with the
  official ngspice, d_cosim with an Icarus that has no libvvp, and NgVeri and
  NGHDL without the HDL component.
- `install` stages a missing or damaged piece from eSim's own pins. It
  downloads over HTTPS, verifies the SHA-256 (and refuses a mismatch),
  extracts the file as eSim's build script does, and swaps it in only once
  the expected executable is there. It does not compile eSim's custom ngspice
  or the libvvp Icarus, and it does not install MSYS2: those come from eSim's
  own installer. Writing under `C:\FOSSEE` needs an administrator prompt;
  without one, install refuses with exit 4.
- `config` shows eSim's two config files and manages the user-level
  `ESIM_*` overrides in `HKCU\Environment`, with a snapshot and `rollback`.
  eSim rewrites the config files itself at every launch.
- `check-updates` compares each tool with the version eSim 2.6 pins.

```powershell
git clone https://github.com/Probot-01/esim-toolchain-manager.git
cd esim-toolchain-manager
py -3.12 -m pip install --user -e .
esimtm status                                          # an installed eSim is found by itself
esimtm install --profile analog --esim-home C:\path\to\eSim   # a downloaded eSim 2.6 tree
esimtm verify --profile analog
```

Tested where: the read-only commands ran on a real Windows 11 host with no
eSim installed ([`docs/demo/windows-host.txt`](docs/demo/windows-host.txt)).
Windows behaviour is unit-tested on fake Windows machines
(`tests/test_windows.py`, on every OS). A real install from nothing runs only
on throwaway GitHub Actions `windows-latest` runners (`.github/workflows/ci.yml`):
`install --profile analog` downloads, verifies and stages eSim's pinned KiCad
and ngspice, then `status --deep`, `verify`, a second no-op install and a
registry `config apply`/`rollback` run. See
[`docs/verification.md`](docs/verification.md) for what that covers.

**CI status:** green at 6f5bd2b on every job: Ubuntu on Python 3.11-3.14,
Windows unit tests on 3.11 and 3.12, and the real Windows install
(`windows-integration`), as reported by the repository owner from the Actions
tab. The repository is private, so there is no badge.

## Usage

| Command | What it does |
|---|---|
| `esimtm status` | every tool's state, version, path and reason, then per-flow readiness |
| `esimtm status --deep` | the same, plus the use-emulating checks (`--gui`: also open a schematic in KiCad's editor under Xvfb) |
| `esimtm doctor` | the same next to eSim's own doctor, with a next step for each problem |
| `esimtm verify [--profile P] [--gui]` | only the use-emulating checks, one line each |
| `esimtm plan --profile P` | the actions install would run, with the exact commands |
| `esimtm install --profile P` | install or repair (`--dry-run`, `--yes`, `--esim-home TREE`, `--allow-root`, `--quarantine-unowned`) |
| `esimtm quarantine list` / `restore [ID]` | files `--quarantine-unowned` moved aside; put one back, byte-identical |
| `esimtm config show` | eSim's two config files, their problems, and the paths eSim will use |
| `esimtm config apply` | repair `~/.nghdl/config.ini`, snapshot first (`--dry-run`, `--set SECTION.KEY=VALUE`) |
| `esimtm config rollback [ID]` | restore a snapshot, the newest by default (`--list`) |
| `esimtm check-updates [--refresh]` | newer apt versions, against the newest tested with eSim 2.6 |
| `esimtm update` | install those, never past the tested maximum (`--allow-untested`, `--dry-run`) |
| `esimtm log [--tail N]` | recent entries of the action log |
| `esimtm --json COMMAND` | machine-readable output ([`docs/json-schema.md`](docs/json-schema.md)) |
| `esimtm --manifest FILE COMMAND` | use another tool manifest |

Profiles: `analog` = KiCad + eSim's ngspice; `digital` = analog + GHDL,
Verilator, Icarus, make, gcc; `full` = digital + eSim's PyQt6 venv.

**A file no package owns** (a stray `/usr/local/bin/ghdl`, an old Verilator in
`/usr/local/bin`) is never deleted. By default install names it as a manual
step. With `--quarantine-unowned` it moves it to
`~/.esim-tm/quarantine/<time>/`, shown in the plan first, so the packaged tool
behind it on PATH is the one eSim runs; `esimtm quarantine restore` puts it
back with its mode and owner (D22).

**The KiCad editor** is checked only with `--gui` (Linux, needs `xvfb-run` and
`xwininfo`: `sudo apt install xvfb x11-utils`; skipped without them). It
opens a schematic in eeschema under Xvfb, as eSim does, with a throwaway
copy of your KiCad settings, and checks that eSim's symbol libraries resolve
for the KiCad that runs (D23).

### Example: a real repair

This was captured in a fresh `esimtm/full-24.04` container (eSim 2.6
installed by its own installer). The fault applied was eval fault F8:
`NGHDL_HOME` was deleted from `~/.nghdl/config.ini`, so eSim silently falls
back to apt's ngspice, which has no NGHDL code models. Full log:
[`eval/audit/integration.log`](eval/audit/integration.log), made by
`eval/audit/integration.sh`.

```
$ esimtm status
esimtm 0.1.0, manifest for eSim 2.6
Ubuntu 24.04.5 LTS, x86_64, support: install, WSL
eSim 2.6 (native, /home/esim/eSim)

TOOL           STATE          VERSION  PATH
gcc            OK             13.3.0   /usr/bin/gcc
               package gcc-13-x86-64-linux-gnu
kicad          OK             9.0.9    /usr/bin/kicad-cli
               package kicad
make           OK             4.3      /usr/bin/make
               package make
python-pyqt6   OK             3.12.3   ~/.esim/env/bin/python3
               eSim's venv, PyQt6 imports work
verilator      OK             5.020    /usr/bin/verilator
               package verilator
ghdl           OK             4.1.0    /usr/bin/ghdl
               package ghdl-common
iverilog       OK             14.0     ~/nghdl-simulator/iverilog/bin/iverilog
               eSim's Icarus build ([COSIM] IVERILOG)
ngspice-nghdl  WRONG_VARIANT  42       /usr/bin/ngspice
               eSim would run apt's ngspice (/usr/bin/ngspice, version 42), not eSim's NGHDL build:
               no ghdl.cm and no ivlng. eSim's build is still at /home/esim/nghdl-simulator, but
               ~/.nghdl/config.ini has no [NGHDL] NGHDL_HOME, so eSim fell back to PATH. Restore
               NGHDL_HOME; no rebuild needed

8 tools: 7 OK, 1 with problems: ngspice-nghdl WRONG_VARIANT.

Flows (can you run it in eSim?):
  ngspice simulation               ready
  Verilog Verifier                 ready
  d_cosim (Icarus) co-simulation   NOT READY: ngspice-nghdl is WRONG_VARIANT (ghdl.cm, ivlng)
  NgVeri (Verilator) models        NOT READY: config: [NGHDL] NGHDL_HOME is not set
  NGHDL (GHDL) VHDL co-simulation  NOT READY: ngspice-nghdl is WRONG_VARIANT (ghdl.cm, ivlng); config: [NGHDL] NGHDL_HOME is not set
  KiCad schematic to netlist       ready
  eSim GUI                         ready
eSim's config files: 1 problem that blocks eSim flows; `esimtm config show` explains, `config apply` repairs what it can.
Run `esimtm doctor` for next steps.
[exit 1]
```

ngspice simulation stays ready: apt's ngspice can still run a plain simulation, and only NGHDL and d_cosim need the code models eSim's own build has. NgVeri is blocked by the config, not by ngspice.

`esimtm install --profile full --yes` then restores `NGHDL_HOME` (a
backed-up config edit) and removes apt's ngspice, so that eSim's own build is
the one found:

```
$ esimtm install --profile full --yes
[1/1] fix-path ngspice-nghdl
    | edited /home/esim/.nghdl/config.ini (backup: /home/esim/.esim-tm/backups/config.ini.20261122T134342320966Z)
    | Reading package lists...
    | Building dependency tree...
    | Reading state information...
    | The following packages will be REMOVED:
    |   ngspice*
    | 0 upgraded, 0 newly installed, 1 to remove and 0 not upgraded.
    | After this operation, 28.9 MB disk space will be freed.
    | (Reading database ... [dpkg progress lines cut here])
    | Removing ngspice (42+ds-3build1) ...

After installing:

  ...

8 tools: 8 OK.
[exit 0]
```

Afterwards `esimtm verify` uses every tool the way eSim does:

```
$ esimtm verify
CHECK       TOOL           RESULT     TIME  MESSAGE
ngspice     ngspice-nghdl  pass       0.0s  RC step response within 1%: 3.1606 V at 1 ms, 4.3233 V
                                            at 2 ms
codemodels  ngspice-nghdl  pass       0.0s  ghdl.cm loads in ngspice; ivlng.so loads
                                            (/home/esim/nghdl-simulator/install_dir/lib/ngspice)
ghdl        ghdl           pass       0.1s  analysed and elaborated with -Wl,stub.o, as NGHDL links
                                            ghdlserver.o
verilator   verilator      pass       0.5s  verilated and built the counter archive with make, as
                                            NgVeri does
icarus      iverilog       pass       0.0s  testbench ran under vvp; libvvp.so loads
kicad       kicad          pass       0.2s  exported a kicadxml netlist with R1
python      python-pyqt6   pass       0.0s  imports PyQt6.QtWidgets, PyQt6.QtSvg, PyQt6.Qsci,
                                            hdlparse

7 of 7 checks passed.
[exit 0]
```

and eSim's real flows (the oracle) all pass: simulation pass, dcosim pass, kicad pass, gui pass, nghdl pass, ngveri pass.

### Files and environment

| What | Where |
|---|---|
| action log (JSON Lines, every command and install step) | `~/.esim-tm/actions.jsonl` |
| eSim installer output | `~/.esim-tm/logs/` |
| config snapshots (`config rollback`) | `~/.esim-tm/snapshots/` |
| `ESIMTM_HOME` | moves all of the above |
| `NO_COLOR` | turns colour off (colour is used only on a terminal) |
| `COLUMNS` | output width; under 80 columns the table becomes a list |

esimtm reads eSim's `~/.esim/config.ini` and `~/.nghdl/config.ini`. It
repairs the second, and writes the first only when it is missing or has no
`eSim_HOME`, always after a snapshot. It never deletes a file that no package
owns. It reads no other configuration and stores no secrets.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | all OK (TOO_NEW is only a warning), done, or nothing to do |
| 1 | problems found (a tool, or a config problem that blocks a flow), updates available, or a tool still not healthy afterwards |
| 2 | usage error or invalid manifest |
| 3 | a change failed or was interrupted; this run's config edits were rolled back |
| 4 | refused (unsupported platform, root without `--allow-root`, no terminal without `--yes`, declined) |

## Verified results

Every number below comes from code in `eval/` and the result files it writes;
[`docs/verification.md`](docs/verification.md) lists each requirement with
the command that checks it and the result. Counts are given, not percentages.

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

## Limitations

- **F2 and F6 are manual unless asked.** esimtm never deletes a file that no
  package owns. A stray `/usr/local/bin/ghdl` or Verilator 4 is reported
  with the exact path to remove; `--quarantine-unowned` moves it aside
  instead, reversibly.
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
- **The KiCad editor is checked only on request** (`--gui`), and only for
  opening a schematic and finding eSim's library files: KiCad's own dialogs
  cannot be read, so libraries KiCad fails to parse are not reported. On a
  healthy eSim 2.6 install KiCad 9 already fails to parse some of eSim's
  legacy `.lib` libraries (`eval/results/kicad-gui.md`).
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

## Development

```sh
make test          # unit tests (no Docker, no network)
make lint          # ruff, the same command as CI
make ci            # the ubuntu CI job: pytest -q, then ruff
make ci-clean      # the same job in clean python:3.11 and 3.12 containers (Docker)
make cov           # branch coverage, htmlcov/
```

The system tests need Docker and the reference images, built with
`docker/build.sh` (see [`docker/README.md`](docker/README.md)), plus an eSim
checkout at the pinned commit for the evaluation ([`eval/README.md`](eval/README.md)):

```sh
make test-docker                 # tests that run the real code in containers
make gate3                       # real probes in 4 images and 7 faults vs a written-down table
make gate7                       # the use-emulating checks on every development fault
make demo                        # real CLI output into docs/demo/
eval/run_eval.sh                 # detection: every checker x every fault x 3 runs, and repairs
bash eval/kicad_gui_real.sh      # the optional kicad-gui check on H0, F7, F14
python3 eval/eval_heldout.py     # the held-out faults
python3 eval/mutations.py run    # the config.ini mutation set
python3 eval/install_matrix.py   # installs from nothing and repairs
python3 eval/audit/functional.py # failure modes of the real CLI
bash eval/audit/integration.sh   # every command in one session, judged by the oracle
```

Developer guides, one per part, each with a traced example and an FAQ, are in
[`docs/guides/`](docs/guides/).

## Repository layout

| Path | What |
|---|---|
| `src/esimtm/` | the tool (`cli.py` is the entry point) |
| `manifests/esim-2.6.toml` | what eSim 2.6 needs, each value citing eSim's code |
| `tests/` | unit tests, golden outputs, recorded-machine helpers |
| `fixtures/` | command output recorded in the reference images |
| `docker/` | the reference images (empty 24.04 and 26.04, analog-only, full eSim 2.6) |
| `eval/` | the oracle (eSim's real flows), faults, baselines, gates, results, audit |
| `docs/` | design, decisions, verification, doctor gaps, JSON schema, guides, demos |
| `tools/` | fixture capture and a JSON observer |

## Future work

- Report the eSim doctor gaps upstream (`docs/doctor-gaps.md`), starting with G1:
  a one-line fix that makes the doctor see an mcode GHDL.
- A held-out set written by someone who has not seen esimtm.
- Parse KiCad symbol libraries in the `--gui` check (today it finds the files,
  but cannot see KiCad's parse errors).

## Credits

- [eSim](https://esim.fossee.in/) by FOSSEE, IIT Bombay. Every requirement in
  the manifest, and every flow the oracle runs, comes from eSim's own source
  at the pinned commit `d86c189`. eSim's own installers do the builds.
- The method follows ConfErr (Keller, Upadhyaya and Candea, DSN 2008) for
  generated configuration faults and PCheck (Xu et al., OSDI 2016) for
  checks that use a component the way the application does.
- Baseline B1 re-implements the detection rules of the 2025 eSim Tool
  Manager (`github.com/Autumn-21/eSim-Tool-Manager`), with each rule cited.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
