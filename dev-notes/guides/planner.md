# Walkthrough: how `esimtm plan` and `esimtm install` work

## The idea in one paragraph

`status` says what each tool's state is. The planner turns that into a list
of things to do, for one profile: analog, digital or full (decision D15).
Each tool in the profile that is not OK gets one action, chosen from its
state. Its dependencies are added only if the tool really needs an action.
Everything is ordered so dependencies come first. `install` shows that
plan, asks, and runs it. It stops at the first failed step, undoes its own
config edits, and finishes by looking at the machine again.

## From state to action

| State | Action | Example |
|---|---|---|
| MISSING | install | `apt-get install make`; for ngspice and Icarus, eSim's `nghdl/install-nghdl.sh --install` |
| OUTDATED | install | apt installs the release's candidate |
| BROKEN | reinstall | GHDL that cannot compile gets its fallback backend `ghdl-gcc`; a damaged NGHDL build is rebuilt by eSim's installer |
| WRONG_VARIANT | switch-variant | purge `ghdl-mcode`, install `ghdl-llvm` (fallback `ghdl-gcc`); apt iverilog gets eSim's Icarus build |
| WRONG_VARIANT, but the build is fine and only `NGHDL_HOME` is gone | fix-path | a backed-up edit of `~/.nghdl/config.ini` |
| SHADOWED, UNKNOWN_VERSION | manual | a suggestion. esimtm never deletes a file no package owns |
| an unowned PATH file in front of a packaged copy, with `--quarantine-unowned` | quarantine | `mv -- /usr/local/bin/ghdl ~/.esim-tm/quarantine/<time>/` (with sudo when the directory is not writable); `esimtm quarantine restore` undoes it (D22) |
| TOO_NEW | approval-needed | "TOO_NEW: needs your approval to downgrade" |

This table is `planner.action_for`. Manual and approval items are shown
under "Needs you" and are never run.

## Tracing one plan: eval fault F8

F8 removed the `NGHDL_HOME` line from `~/.nghdl/config.ini` and installed
apt's ngspice 42 over `/usr/bin/ngspice`. The golden output is
`tests/golden/plan/F8.full.txt`.

1. **The state.** The probes resolve ngspice the way eSim does: no
   `$ESIM_NGSPICE`, no `NGHDL_HOME`, so they fall back to PATH and find
   `/usr/bin/ngspice`. `dpkg -S` says it belongs to the `ngspice` package, so
   its provenance is `apt`. They also notice that
   `~/nghdl-simulator/install_dir/bin/ngspice` still exists
   (`facts["nghdl_build"]`). The classifier says WRONG_VARIANT ("not eSim's
   NGHDL build"), with OUTDATED kept as a second finding (42 < 44). Its
   reason ends with "Restore NGHDL_HOME; no rebuild needed".
2. **The action.** In `action_for`, the tool is ngspice-nghdl, the state is
   WRONG_VARIANT, there is a build on disk, and the config has no
   `NGHDL_HOME`. So it calls `_fix_nghdl_home`, which plans:
   - a `ConfigEdit`: set `[NGHDL] NGHDL_HOME = /home/esim/nghdl-simulator`
     in `~/.nghdl/config.ini`;
   - since the first ngspice on PATH belongs to the apt package, two more
     commands that do what eSim's installer does (install-nghdl.sh:353-356):
     `apt-get purge -y ngspice`, then
     `ln -sf ~/nghdl-simulator/install_dir/bin/ngspice /usr/bin/ngspice`.
3. **Dependencies.** fix-path is automatic, so ngspice's dependencies
   (verilator, ghdl, make, gcc, iverilog) are checked. They are all OK, so
   nothing is added.
4. **Ordering.** There is one action, so there is nothing to order. On an
   empty machine the order comes from `manifest.install_order` (Kahn's
   algorithm): gcc, kicad, make, python-pyqt6, verilator, ghdl, then one
   delegate action for iverilog and ngspice-nghdl together. Both come from
   the same run of eSim's script.
5. **Annotations.** backend `config`; needs sudo (for the purge and the
   link); no network; nothing to download.
6. **Running it** (`installer.PlanRunner`):
   1. `ConfigEditor.apply` copies the file to
      `~/.esim-tm/backups/config.ini.<time>`, writes the new content to a
      temporary file and moves it over the original.
   2. The purge and the link run.
   3. If one of them fails, `rollback()` puts the original config back, the
      run stops, and esimtm exits 3 with the failing command.
7. **After.** `install` takes a new snapshot. eSim now resolves its own
   build again, so ngspice is OK, and the oracle's dcosim, nghdl and ngveri
   flows pass again (`eval/install/results.md`, F8-repair).

## The rules that keep it safe

- `--dry-run` and `plan` never change anything.
- Without `--yes`, install asks. Without a terminal and without `--yes`, it
  refuses (exit 4). It also refuses as root (unless `--allow-root`) and on
  platforms that are not install targets.
- apt is called as
  `sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get -o DPkg::Lock::Timeout=120 ...`.
  It never prompts, and it waits up to 120 s for another apt to finish.
- Every action's start and end go to `~/.esim-tm/actions.jsonl`. eSim's
  installer output goes to `~/.esim-tm/logs/<time>-install-nghdl.log`.

## FAQ

1. **Why does `install --profile analog` on an empty machine also install
   GHDL and Verilator?**
   Because eSim's ngspice exists only as a build made by
   `nghdl/install-nghdl.sh`, and that script needs, and installs, Verilator,
   GHDL and Icarus too. The manifest records this as ngspice-nghdl's
   `depends_on`. On a machine where ngspice is already fine, analog does
   not touch GHDL at all: a broken mcode GHDL (F3) gives an empty analog plan.

2. **Why not rebuild ngspice your own way?**
   eSim's build has patches, code models and a config file that eSim's code
   reads (`~/.nghdl/config.ini`). Running eSim's own script keeps esimtm
   exactly in step with eSim. esimtm checks the prerequisites first (make,
   gcc, 2 GB free) and records the script's full output.

3. **What happens if a step fails halfway?**
   The run stops at that step; nothing after it runs. Config edits made
   earlier in the same run are restored from their backups. The exact
   failing command is printed and logged, and the exit code is 3. Packages
   apt already installed stay installed, as with apt itself. A rerun plans
   only what is still missing.

4. **How do you know a second run does nothing?**
   The plan comes from the machine's current state, not from a stored list
   of what esimtm installed. After a successful install every profile tool
   is OK, so there is no action to plan. `eval/run_install.sh` checks this
   in a fresh container: the second install must print "Nothing to
   install.", and the log must hold each action exactly once.

5. **Why is KiCad 10 not downgraded automatically?**
   KiCad 10 still exported eSim's netlists in our tests (eval F7), so it is
   a warning, not a fault. A downgrade could break the user's other KiCad
   projects, so esimtm shows it under "Needs you" and leaves the choice to
   the user.
