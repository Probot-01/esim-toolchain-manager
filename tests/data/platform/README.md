# Platform test data

| File | Where it came from |
|---|---|
| `ubuntu-24.04.os-release` | `cat /etc/os-release` in `esimtm/empty-24.04:d86c189` |
| `ubuntu-26.04.os-release` | `cat /etc/os-release` in `esimtm/empty-26.04:d86c189` |
| `ubuntu-25.04.os-release` | `cat /etc/os-release` in `ubuntu:25.04` |
| `debian-12.os-release` | `cat /etc/os-release` in `debian:12` |
| `fedora-41.os-release` | `cat /etc/os-release` in `fedora:41` |
| `wsl2.proc-version` | `/proc/version` on the WSL2 dev machine (2026-11-21) |
| `wsl1.proc-version` | hand-written in the WSL1 format (kernel `4.4.0-*-Microsoft`, capital M) |
| `native-ubuntu.proc-version` | hand-written in the format of a stock Ubuntu 24.04 kernel |

All captured 2026-11-21. The two hand-written files only need the shape of the
string; the real WSL2 one is the important case.
