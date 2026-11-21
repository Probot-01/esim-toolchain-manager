# Reference images

Docker images that pin down "what a machine looks like" at each stage of an
eSim install. They are the ground truth for the fixture corpus
(`fixtures/`, made by `tools/capture_fixtures.py`) and, later, for esimtm's
end-to-end tests.

Every image is tagged and labelled with the pinned eSim commit
(`d86c1891b4e1aced7ce84b910d6fba17025bd87c`, see `docs/decisions.md`):
tag `esimtm/<image>:d86c189`, label `io.esimtm.esim-sha`.

| Image | Based on | Contents | Represents |
|---|---|---|---|
| `empty-24.04` | `ubuntu:24.04` | `sudo`, `ca-certificates`, user `esim` (passwordless sudo) | A fresh 24.04 machine |
| `empty-26.04` | `ubuntu:26.04` | same as above | A fresh 26.04 machine |
| `analog-24.04` | `empty-24.04` | KiCad 9 (KiCad 9.0 PPA), Verilator, GHDL (llvm), make, gcc. **No eSim.** | A user who installed the tools by hand |
| `full-24.04` | `empty-24.04` | eSim at the pinned SHA, installed by its own `Ubuntu/install-eSim.sh --install` | A complete, working eSim 2.6 install |

All images run as user `esim` (`HOME=/home/esim`) with
`LC_ALL=C.UTF-8` and `DEBIAN_FRONTEND=noninteractive`. apt lists are left in
place so `apt-cache policy` reports real candidate versions.

## Build times and sizes (2026-11-21)

Measured on Docker Desktop 29.8.1 / WSL2 with 20 CPUs and ~7.6 GiB RAM.
Times are from a cold build, except that base images were already pulled.

| Image | Build time | Size |
|---|---|---|
| `empty-24.04` | 11 s | 220 MB |
| `empty-26.04` | 12 s | 244 MB |
| `analog-24.04` | 129 s | 2.37 GB |
| `full-24.04` | 461 s (eSim installer ~293 s, of which NGHDL ngspice + Icarus build ~150 s) | 6.54 GB |

full-24.04 built on the second attempt. The first attempt failed at step 9/11
after about 280 s (see the debconf note below). The doctor result is saved in
`eval/full-24.04-doctor.txt`: 13/13 checks OK, "All checks passed."

## Building

```sh
docker/build.sh                 # all four, in dependency order
docker/build.sh full-24.04      # just one (empty-24.04 must exist first)
```

`build.sh` appends `image<TAB>seconds<TAB>size` to `docker/build-times.txt`.

## full-24.04: running eSim's installer unattended

The installer is run unmodified. Its `read -rp` prompts are answered on stdin
(`printf 'n\n...' |`); on a fresh image only two of them fire:

| Prompt (install-eSim.sh at the pinned SHA) | When | Answer |
|---|---|---|
| `:1226` behind a proxy? | always | `n` |
| `:801` remove the /usr/local GHDL? | only if `/usr/local/bin/ghdl` exists | never asked here |
| `:897` remove old KiCad? | only if an older KiCad is installed | never asked here |
| `:1079` install the IHP Open PDK? | always | `n` |
| `:1353` uninstall confirmation | `--uninstall` only | not on this path |

One test-image change is needed: `sudo` resets the environment, so
`DEBIAN_FRONTEND=noninteractive` does not reach the installer's
`sudo apt-get`. debconf then falls back to its Teletype frontend and reads
stdin, swallowing the prompt answers. The first build died at step 9/11 (the
IHP prompt) for this reason. `full-24.04.Dockerfile` adds
`Defaults env_keep += "DEBIAN_FRONTEND"` to sudoers. A real user at a terminal
would just see the debconf questions. eSim itself is not patched.

No TTY, systemd or display is needed. The UI checks for `/dev/tty` and falls
back to plain output if there isn't one. The installer sets
`NEEDRESTART_MODE=l` itself. The final step runs eSim's own doctor
(`Application.py --doctor`). The image's default command runs it again:

```sh
docker run --rm esimtm/full-24.04:d86c189      # = esim --doctor
```

No patches to eSim were needed (`docker/patches/` does not exist).
