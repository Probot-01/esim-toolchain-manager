# esimtm

`esimtm` is an eSim-aware toolchain manager: a command-line tool that checks,
installs and verifies the external tools [eSim](https://esim.fossee.in/)
depends on (KiCad, ngspice, GHDL, Verilator and others). It is being built for
Task 5 of the FOSSEE eSim screening. **Status: early development.**

## Requirements

- Ubuntu 24.04 or 26.04
- Python 3.11+

## Quick start

On a fresh Ubuntu, first: `sudo apt install python3-venv make`.

```sh
make venv && make test      # make cov: branch coverage + htmlcov/; make lint
python3 -m esimtm --help
```

(Run from the repo root; inside the venv use `.venv/bin/python -m esimtm`.)

## Usage

```sh
python3 -m esimtm status            # every tool's state, version, path and reason
python3 -m esimtm doctor            # the same, next to eSim's own doctor, with next steps
python3 -m esimtm status --deep     # also use each tool the way eSim does (about 2 s)
python3 -m esimtm verify            # just those checks, one line each
python3 -m esimtm plan --profile analog        # what install would do (analog, digital, full)
python3 -m esimtm install --profile analog     # do it (asks first; --yes, --dry-run)
python3 -m esimtm log --tail 5      # recent entries of ~/.esim-tm/actions.jsonl
python3 -m esimtm config show       # eSim's two config files, problems, the paths eSim uses
python3 -m esimtm config apply      # repair ~/.nghdl/config.ini (snapshot first)
python3 -m esimtm config rollback   # put the files back as the newest snapshot has them
python3 -m esimtm --json status     # machine-readable (docs/json-schema.md)
python3 -m esimtm check-updates     # newer apt versions, against the newest tested
python3 -m esimtm update            # install those updates, never past the tested maximum
```

Exit codes: 0 all OK, 1 problems found, 2 usage error. Example output from
the reference images is in `docs/demo/`. The design is in `docs/design.md`.

To see what esimtm observes on this machine, every tool's state as JSON:
`python3 tools/observe.py`. `make gate3` runs the same in each
reference Docker image and eval fault (needs the images, `docker/README.md`)
and writes `eval/gate3/results.md`.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
