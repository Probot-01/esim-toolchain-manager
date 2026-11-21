# eval/: ground truth for esimtm

Tells us whether eSim *actually works* on a machine, so that esimtm's checks
(and eSim's own doctor) can be scored against it.

| File | What it is |
|---|---|
| `oracle.sh` | Runs eSim's real flows headless in a container. Prints one JSON object `{flow: pass\|fail, reasons, values}` |
| `oracle_nghdl.py`, `oracle_ngveri.py`, `oracle_dcosim.py` | Helpers for three of those flows (see their docstrings) |
| `oracle_reference.json` | Healthy (H0) measurements the `simulation` flow must match within 1% |
| `faults/*.sh` | One case each: H0, H1 healthy; F1–F15 faults. Header: id, desc, cited source, emulated? |
| `run_oracle_matrix.sh` | Every case in a fresh container, N runs, plus eSim's doctor per case |
| `summarize_matrix.py` | Writes `oracle_truth.json` / `oracle_truth.md`, reports flaky flows |
| `runs/run<N>/<case>.json` | Raw oracle output per run |
| `doctor/<case>.txt` | `esim --doctor` output per case (input to `docs/doctor-gaps.md`) |
| `full-24.04-doctor.txt` | Doctor on the untouched image (T1.1) |

The oracle **never imports esimtm and never runs eSim's doctor**. Its inputs
come only from eSim's own files: `Examples/`, `nghdl/Example/`, the
library's `AN1186/d_flop.v`, and eSim's own d_cosim test vehicle (Examples
has no d_cosim project). Never our fixtures. The flows, and the eSim code each
one mirrors, are listed at the top of `oracle.sh`.

## Prerequisites

1. The images: `docker/build.sh` (needs `esimtm/full-24.04:d86c189`).
2. The pinned eSim tree at `~/refs/eSim`, checked out at
   `d86c1891b4e1aced7ce84b910d6fba17025bd87c` (see `docs/decisions.md`). It is
   mounted read-only as the oracle's pristine input.
3. A local deb cache so fault cases install offline and the same way every
   time (`~/esimtm-debcache`, ~120 MB):

   ```sh
   mkdir -p ~/esimtm-debcache/kicad10 && chmod -R 777 ~/esimtm-debcache
   docker run --rm -v ~/esimtm-debcache:/cache esimtm/full-24.04:d86c189 bash -c '
     sudo apt-get install --download-only -y -o Dir::Cache::archives=/cache ghdl-mcode iverilog ngspice'
   docker run --rm -v ~/esimtm-debcache/kicad10:/cache esimtm/full-24.04:d86c189 bash -c '
     sudo mkdir -p /cache/partial && sudo add-apt-repository -y ppa:kicad/kicad-10.0-releases &&
     sudo apt-get install --download-only -y -o Dir::Cache::archives=/cache \
       kicad kicad-footprints kicad-libraries kicad-symbols kicad-templates'
   ```

## Running

One oracle run on the healthy image:

```sh
docker run --rm -v ~/refs/eSim:/oracle/eSim:ro -v "$PWD/eval":/oracle/eval:ro \
  esimtm/full-24.04:d86c189 bash /oracle/eval/oracle.sh
```

One fault case by hand (apply, then the oracle, in the same fresh container):

```sh
docker run --rm -v ~/refs/eSim:/oracle/eSim:ro -v "$PWD/eval":/oracle/eval:ro \
  -v ~/esimtm-debcache:/oracle/debs:ro esimtm/full-24.04:d86c189 \
  bash -c 'bash /oracle/eval/faults/F3.sh && bash /oracle/eval/oracle.sh'
```

The whole matrix (3 runs, ~20 min on the dev box), then the summary:

```sh
eval/run_oracle_matrix.sh 3          # or: eval/run_oracle_matrix.sh 1 F3 F12
```

`ORACLE_FLOWS="simulation dcosim"` runs a subset of flows. `ORACLE_RECORD=1`
prints the simulation values without comparing them, which is how
`oracle_reference.json` was made.
