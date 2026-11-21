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

To see what esimtm observes on this machine, every tool's state as JSON:
`python3 tools/observe.py --version-stub`. `make gate3` runs the same in each
reference Docker image and eval fault (needs the images, `docker/README.md`)
and writes `eval/gate3/results.md`.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
