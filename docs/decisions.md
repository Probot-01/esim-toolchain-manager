# Decision log

ADR-style record of project decisions. Each entry: status, date, decision.
New decisions get the next number; superseded ones stay, marked as such.

## D1 — Target eSim 2.6

- Status: accepted, 2026-11-21
- Target eSim 2.6. eSim 2.5 installs are detected and reported as older.

## D2 — Python >= 3.11, stdlib-only core

- Status: accepted, 2026-11-21
- Require Python 3.11 or newer. The core has no runtime dependencies; dev tools
  (pytest, pytest-cov, ruff) are optional extras.

## D3 — WSL2 + Docker Desktop for development

- Status: accepted, 2026-11-21
- Develop on WSL2 with Docker Desktop for clean-distro testing. A VirtualBox VM
  is the fallback if Docker cannot cover a case.

## D4 — Division of work

- Status: accepted, 2026-11-21
- Saad writes `versions`, `planner` and the CLI. Claude drafts the other
  modules, and Saad walks through each one at checkpoints.

## D5 — Supported platforms

- Status: accepted, 2026-11-21
- Install support on Ubuntu 24.04 and 26.04. Flatpak and Windows installs are
  detected read-only.

## D6 — License

- Status: accepted, 2026-11-21
- GPL-3.0-or-later, matching eSim.

## D7 — Tool name

- Status: accepted, 2026-11-21
- The tool is called `esimtm`.

## D8 — Interface

- Status: accepted, 2026-11-21
- No GUI. A CLI with `--json` output for machine use.

## D9 — Windows detection

- Status: accepted, 2026-11-21
- Read-only Windows detection only if time allows.

## D10 — Upstream contribution

- Status: accepted, 2026-11-21
- No pull request to upstream eSim before the screening submission.

## eSim reference

Pinned upstream checkout used as the reference for paths, versions and
install scripts. It lives outside this repo at `~/refs/eSim` (WSL).

| Field | Value |
|---|---|
| Repository | https://github.com/FOSSEE/eSim |
| Commit | `d86c1891b4e1aced7ce84b910d6fba17025bd87c` |
| Commit date | 2026-10-14T14:18:36+05:30 |
| Commit subject | Add release notes for version 2.6 |
| `VERSION` | `2.6` |
| Pinned on | 2026-11-21 (this was also `master` HEAD on that date) |

To recreate:

```sh
mkdir -p ~/refs && git clone https://github.com/FOSSEE/eSim.git ~/refs/eSim
git -C ~/refs/eSim checkout d86c1891b4e1aced7ce84b910d6fba17025bd87c
```
