# Walkthrough: how `esimtm check-updates` and `esimtm update` work

## The idea in one paragraph

apt always offers the newest version it knows. For eSim that is not always
safe: KiCad 10 came out in March 2026, but esimtm (and eSim 2.6's installer)
have only tested KiCad 9. `check-updates` asks apt what is installed and
what it could install, and compares that with the newest version the
manifest says is tested. `update` installs updates only up to that tested
maximum, unless you pass `--allow-untested`. Code: `src/esimtm/updates.py`.
Tests: `tests/test_updates.py`. Real runs: `docs/demo/updates.txt`.

## Where the three versions come from

| Version | Source | Example (KiCad on 24.04 with the 10.0 PPA added) |
|---|---|---|
| installed | `apt-cache policy` "Installed:" (and the probes, for the INSTALLED column) | 9.0.9~ubuntu24.04.1 |
| candidate | `apt-cache policy` "Candidate:" (what a plain `apt-get install` would take) | 10.0.8~ubuntu24.04.1 |
| tested maximum | the manifest: `too_new_from` when set, else `tested_max` (decision D11) | below 10 |

`apt-cache policy` also prints the whole version table: every version any
configured repository offers, with its pin priority. esimtm reads all of it
(`parse_policy`), not just the candidate, which matters below.

The ceiling test is the same one the classifier uses for the TOO_NEW state,
`classifier.beyond_tested`, so `status` and `update` can never disagree
about what "tested" means.

## Which packages are looked at

The same lists `install` uses (`package_set`): KiCad's five packages from the
manifest, `verilator`, `make`, `build-essential` and `g++` for gcc, the GHDL
backends (`ghdl-llvm`, `ghdl-gcc`; never `ghdl` or `ghdl-mcode`), and only
the Qt packages for PyQt6 (its base list is half of Ubuntu).

## The statuses, decided per tool (`check_tool`)

1. **not-managed** when the manifest's backend is not apt: ngspice and Icarus
   are built from source by eSim's `nghdl/install-nghdl.sh`; a newer one comes
   with a newer eSim. Also when eSim runs a binary that no package owns (eval
   F6's `/usr/local/bin/verilator`): updating apt's package would not change
   what eSim runs.
2. **not-installed** when none of the tool's packages is installed.
3. Otherwise each installed package is decided on its own
   (`decide_package`):
   - the versions that count are newer than the installed one, offered by a
     repository (not only remembered by dpkg), and not pinned below 0;
   - of those, the ones at or below the tested maximum are allowed;
   - the target is apt's candidate if it is allowed, else the newest allowed
     version, else nothing.
4. The tool is **update-available** if any package has a target,
   **update-beyond-tested** if the only newer versions are past the ceiling,
   and **up-to-date** otherwise.

So the ceiling works per version, not per package. If the 9.0 PPA ships
9.0.10 while the 10.0 PPA ships 10.0.8, apt's candidate is 10.0.8, but
esimtm picks `kicad=9.0.10~ubuntu24.04.1`
(`test_the_ceiling_picks_the_newest_tested_version_not_apts_candidate`).
Nothing is ever downgraded.

## Tracing the two real cases

**KiCad 10** (`full-24.04+kicad10-ppa`, a real capture after
`add-apt-repository ppa:kicad/kicad-10.0-releases`): installed 9.0.9,
candidate 10.0.8. 10.0.8 is at `too_new_from = "10"`, so it is not allowed,
and no other newer version exists. Status: update-beyond-tested, "apt offers
10.0.8~ubuntu24.04.1, past the tested maximum (below 10)". `update` says
"Nothing to update within the tested maximum." and runs no apt command.
`update --allow-untested` would pin all five KiCad packages to 10.0.8.

**A GHDL packaging fix** (`full-24.04+ghdl-old`: GHDL taken back to noble's
4.1.0+dfsg-0ubuntu2): noble-updates has 4.1.0+dfsg-0ubuntu2.1. Same
upstream GHDL, so the UPDATE TO column shows the whole Debian version.
`update` runs one command:

```
sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get -o DPkg::Lock::Timeout=120 \
  install -y --only-upgrade --no-install-recommends \
  ghdl-llvm=4.1.0+dfsg-0ubuntu2.1 ghdl-gcc=4.1.0+dfsg-0ubuntu2.1
```

`--only-upgrade` means apt will not install a package that is not there,
and the `=version` pins mean apt cannot pick a different version than the one
shown. apt brings `ghdl-common` and `libghdl` along, because the backends
depend on their exact version. The container run in `docs/demo/updates.txt`
does this for real and then shows GHDL OK.

## `update`, step by step

1. Refuse (exit 4) on a platform esimtm does not install on, as root without
   `--allow-root`, or with no terminal and no `--yes`.
2. With `--refresh`, run `sudo apt-get update` first. Without it, the answer
   is only as fresh as the last `apt-get update` (both commands say so).
3. Probe the machine, decide, print the table and the exact commands.
   `--dry-run` stops here.
4. Ask, unless `--yes`.
5. Run one apt-get command per tool, in install order, through the same
   `Apt` executor as `install` (lock timeout, clear errors). The first
   failure stops the run: exit 3, with the failing command.
6. Probe again and print each updated tool's state. If one is not healthy,
   exit 1 and print the exact `apt-get install --allow-downgrades pkg=old`
   command that goes back. esimtm does not downgrade by itself: a downgrade
   can remove packages, so it is the user's call.

Every run is logged: `check-updates` with each tool's status, `update` with
the pins it ran and any failure.

## Limits

- `apt-mark hold` is not read: a held package is reported as updatable, and
  apt then refuses to upgrade it (the step fails with apt's message).
- Only apt is checked. Upstream release checks (Repology or GitHub, option O2
  in the plan) are not done.
- The ceiling applies to every package of a tool with the tool's tested
  maximum. That is right for KiCad's packages and the GHDL backends, which
  share one version; gcc and PyQt6 have no ceiling.
