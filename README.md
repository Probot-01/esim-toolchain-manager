# esimtm

esimtm is an eSim-aware toolchain manager. It checks, installs, repairs,
configures and updates the external tools that [eSim](https://esim.fossee.in/)
2.6 needs on Ubuntu: eSim's own ngspice build with its code models, KiCad,
GHDL, Verilator, Icarus Verilog with libvvp, make, gcc and eSim's PyQt6
environment. It was written for FOSSEE eSim Task 5.

It judges each tool the way eSim itself finds and uses it, and it can show
where eSim's own `esim --doctor` is wrong. On 12 real toolchain faults,
checked against eSim's actual flows, esimtm named the right cause in all 12
with no false alarm; eSim's doctor did so in 5 (`eval/results/dev.md`).

The design, with the evaluation, is in [`docs/design.md`](docs/design.md).

## Features

- **Check** every tool: one state per tool (OK, MISSING, OUTDATED, TOO_NEW,
  WRONG_VARIANT, SHADOWED, BROKEN, UNKNOWN_VERSION) with the reason and the
  evidence (path, version, package).
- **Use each tool as eSim does** (`--deep`): an ngspice simulation checked
  against the exact answer, the NGHDL `-Wl` link, a Verilator build, an
  Icarus run with libvvp, a KiCad netlist export, the GUI imports. About 1.5 s.
- **Compare with eSim's own doctor**, side by side, with a next step for
  every problem.
- **Install** a profile (`analog`, `digital`, `full`) from a dependency-ordered
  plan shown first, using apt and eSim's own installer; repairs broken tools.
- **Configure** eSim's paths: show them, repair `~/.nghdl/config.ini`, and
  roll back any change from a snapshot.
- **Update** within the newest tested versions only.
- **Log** every command to a JSON Lines file; `--json` output for scripts.
- Python standard library only: nothing to `pip install` to run it.

## Requirements

- Ubuntu 24.04 (main target) or 26.04. Other systems: read-only checks.
- Python 3.11 or newer (Ubuntu 24.04 has 3.12).
- `sudo` rights for `install`, `update` and some repairs (esimtm asks first).

## Quick start on a fresh Ubuntu 24.04

```sh
sudo apt-get update
sudo apt-get install -y git make python3 python3-venv
git clone https://github.com/Probot-01/esim-toolchain-manager.git
cd esim-toolchain-manager
make venv                      # .venv with esimtm and the test tools
. .venv/bin/activate
esimtm status                  # what is installed, and is it right for eSim?
esimtm plan --profile analog   # what install would do
esimtm install --profile analog   # do it (shows the plan, asks first)
esimtm status --deep          # the analog tools OK; python-pyqt6 belongs to the full profile
```

A transcript of exactly these steps in a fresh Ubuntu 24.04 container is in
[`docs/demo/fresh-clone.txt`](docs/demo/fresh-clone.txt) (a few minutes, most of it
KiCad and eSim's simulator build).

Installing ngspice and Icarus uses eSim's own installer, so it needs an eSim
2.6 tree: esimtm finds an installed eSim by itself; for a downloaded but not
installed eSim, pass `--esim-home ~/eSim` to `plan` and `install`.

Without the venv, from the repository root: `PYTHONPATH=src python3 -m esimtm status`.

## Commands

| Command | Example |
|---|---|
| `status` | `esimtm status`: every tool's state, version, path and reason |
| `status --deep` | `esimtm status --deep`: also use each tool the way eSim does |
| `doctor` | `esimtm doctor`: the same, next to eSim's own doctor, with next steps |
| `verify` | `esimtm verify --profile digital`: only the use-emulating checks, one line each |
| `plan` | `esimtm plan --profile full`: the actions install would run, with exact commands |
| `install` | `esimtm install --profile analog --yes`: install or repair (`--dry-run`, `--esim-home TREE`, `--allow-root`) |
| `config show` | `esimtm config show`: eSim's two config files and the paths eSim will use |
| `config apply` | `esimtm config apply --dry-run`: repair `~/.nghdl/config.ini` (snapshot first) |
| `config rollback` | `esimtm config rollback --list`: restore a snapshot (the newest, or an id) |
| `check-updates` | `esimtm check-updates`: newer apt versions, against the newest tested |
| `update` | `esimtm update --dry-run`: install those, never past the tested maximum (`--allow-untested`) |
| `log` | `esimtm log --tail 5`: recent entries of the action log |
| `--json` | `esimtm --json status`: machine-readable output, see [`docs/json-schema.md`](docs/json-schema.md) |
| `--manifest` | `esimtm --manifest my.toml status`: use another tool manifest |
| `--version` | `esimtm --version` |

Example output from the reference images is in [`docs/demo/`](docs/demo/).

**Log.** Every command is recorded in `~/.esim-tm/actions.jsonl` (set
`ESIMTM_HOME` to move it); eSim installer output goes to `~/.esim-tm/logs/`
and config snapshots to `~/.esim-tm/snapshots/`.

**Exit codes.**

| Code | Meaning |
|---|---|
| 0 | all OK (TOO_NEW is only a warning), done, or nothing to do |
| 1 | problems found, updates available, or a tool still not healthy afterwards |
| 2 | usage error or invalid manifest |
| 3 | a change failed; this run's config edits were rolled back |
| 4 | refused (unsupported platform, root without `--allow-root`, no terminal without `--yes`, declined) |

## Tests and gates

```sh
make test          # unit tests (no Docker, no network)
make lint          # ruff
make cov           # branch coverage, htmlcov/
```

The gates need Docker and the reference images, built with
`docker/build.sh` (see [`docker/README.md`](docker/README.md)):

```sh
make test-docker   # tests that run the real code in containers
make gate3         # real probes in 4 images and 7 faults vs a written-down table
make gate7         # the use-emulating checks on every development fault
make demo          # real CLI output into docs/demo/
eval/run_eval.sh   # the full evaluation (needs ~/refs/eSim at the pinned commit, eval/README.md)
```

## Repository layout

| Path | What |
|---|---|
| `src/esimtm/` | the tool (`cli.py` is the entry point) |
| `manifests/esim-2.6.toml` | what eSim 2.6 needs, each value citing eSim's code |
| `tests/` | unit tests, golden outputs, recorded-machine helpers |
| `fixtures/` | command output recorded in the reference images |
| `docker/` | the reference images (empty, analog-only, full eSim 2.6) |
| `eval/` | the oracle (eSim's real flows), faults, gates, baselines, results |
| `docs/` | design, decisions, doctor audit, JSON schema, walkthroughs, demos |
| `tools/` | fixture capture and a JSON observer |

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
