# Development environment

Recorded 2026-11-21.

| Component | Version |
|---|---|
| Host OS | Windows 11 |
| Linux | WSL2, Ubuntu 26.04 LTS |
| Python (WSL) | 3.14.4 |
| Docker Desktop | 29.8.1 (20 CPUs, ~7.6 GiB RAM, WSL integration on) |

## Notes on the WSL install

- Stock WSL Ubuntu 26.04 here has no `python3.14-venv` (no `ensurepip`), no
  `pip` and no `make`. `make venv` needs `sudo apt install python3.14-venv make`
  first. Until then, the skeleton was verified in Docker instead: `make venv`,
  `make test` and `make lint` all pass in `python:3.14-slim` and
  `python:3.11-slim` (4 tests passed, ruff clean).
- `gh` is not installed in WSL; GitHub credentials live in Windows Git
  (Git Credential Manager). WSL git has no credentials configured.

## Ubuntu archive checks (Docker, 2026-11-21)

### Ubuntu 25.04 (plucky) — EOL

`docker run --rm ubuntu:25.04 bash -c "apt-get update 2>&1 | tail -3"`

```
Get:17 http://archive.ubuntu.com/ubuntu plucky-backports/universe amd64 Packages [4040 B]
Fetched 25.2 MB in 2min 10s (195 kB/s)
Reading package lists...
```

25.04 is past end of life, but its indexes were still served from
`archive.ubuntu.com` on this date (not yet moved to `old-releases`). It should
not be a supported target; expect it to break once the archive moves.

### Candidate versions

`apt-cache policy kicad ngspice verilator ghdl-llvm iverilog`

| Package | Ubuntu 24.04 | Ubuntu 26.04 |
|---|---|---|
| kicad | 7.0.11+dfsg-1build4 | 9.0.8+dfsg-1 |
| ngspice | 42+ds-3build1 | 45.2+ds-1 |
| verilator | 5.020-1 | 5.032-1 |
| ghdl-llvm | 4.1.0+dfsg-0ubuntu2.1 | 5.0.1+dfsg-1ubuntu1 |
| iverilog | 12.0-2build2 | 12.0-3 |
