# esimtm

esimtm is an eSim-aware toolchain manager for [eSim](https://esim.fossee.in/)
2.6 on Ubuntu. It checks, installs, repairs, configures and updates the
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
- **Compare with eSim's own doctor** (`doctor`), side by side, with a next
  step for every problem.
- **Install or repair** a profile (`analog`, `digital`, `full`) from a
  dependency-ordered plan that is shown first. It uses apt and eSim's own
  `install-nghdl.sh`; Ctrl-C or a failed step rolls back this run's config
  edits.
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

- Ubuntu 24.04 (main target) or 26.04, x86_64. Ubuntu 23.04 and 25.04 are
  detect-only. Other Linux systems, and non-x86_64 machines, get read-only
  checks, and install is refused there with a reason. Windows and macOS are
  not supported: esimtm says so and exits 4.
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

These exact steps ran in fresh containers, with an eSim 2.6 tree at
`~/eSim`. The transcripts are
[`docs/demo/fresh-clone.txt`](docs/demo/fresh-clone.txt) (Ubuntu 24.04) and
[`docs/demo/fresh-clone-26.04.txt`](docs/demo/fresh-clone-26.04.txt), made by
`eval/fresh_clone.sh`. Most of the few minutes is KiCad and eSim's simulator
build.

Without the venv, from the repository root:
`PYTHONPATH=src python3 -m esimtm status`.

## Usage

| Command | What it does |
|---|---|
| `esimtm status` | every tool's state, version, path and reason, then per-flow readiness |
| `esimtm status --deep` | the same, plus the use-emulating checks |
| `esimtm doctor` | the same next to eSim's own doctor, with a next step for each problem |
| `esimtm verify [--profile P]` | only the use-emulating checks, one line each |
| `esimtm plan --profile P` | the actions install would run, with the exact commands |
| `esimtm install --profile P` | install or repair (`--dry-run`, `--yes`, `--esim-home TREE`, `--allow-root`) |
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

### Example: a real repair

This was captured in a fresh `esimtm/full-24.04` container (eSim 2.6
installed by its own installer). The fault applied was eval fault F8:
`NGHDL_HOME` was deleted from `~/.nghdl/config.ini`, so eSim silently falls
back to apt's ngspice, which has no NGHDL code models. Full log:
[`eval/audit/integration.log`](eval/audit/integration.log), made by
`eval/audit/integration.sh`.

{{STATUS_F8}}

`esimtm install --profile full --yes` then restores `NGHDL_HOME` (a
backed-up config edit) and removes apt's ngspice, so that eSim's own build is
the one found:

{{INSTALL_F8}}

Afterwards `esimtm verify` uses every tool the way eSim does:

{{VERIFY_AFTER}}

and eSim's real flows (the oracle) all pass: {{ORACLE_AFTER}}.

### Files and environment

| What | Where |
|---|---|
| action log (JSON Lines, every command and install step) | `~/.esim-tm/actions.jsonl` |
| eSim installer output | `~/.esim-tm/logs/` |
| config snapshots (`config rollback`) | `~/.esim-tm/snapshots/` |
| `ESIMTM_HOME` | moves all of the above |
| `NO_COLOR` | turns colour off (colour is used only on a terminal) |
| `COLUMNS` | output width; under 80 columns the table becomes a list |

esimtm reads eSim's `~/.esim/config.ini` and `~/.nghdl/config.ini` and
writes only the second, always after a snapshot. It never deletes a file
that no package owns. It reads no other configuration and stores no secrets.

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

{{RESULTS}}

## Limitations

{{LIMITATIONS}}

## Development

```sh
make test          # unit tests (no Docker, no network)
make lint          # ruff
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
eval/run_eval.sh                 # detection: every checker x every fault x 3 runs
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

{{FUTURE}}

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
