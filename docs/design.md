# esimtm: design document

esimtm is an eSim-aware toolchain manager. It checks, installs, repairs,
configures and updates the external tools that [eSim](https://esim.fossee.in/)
2.6 needs on Ubuntu and Windows, and it can show where eSim's own toolchain doctor is
wrong. It was written for FOSSEE eSim Task 5.

This document describes the code on the `final` branch. Every module, command
and number below can be checked in the repository. Decisions are recorded
with their reasons in `docs/decisions.md` (D1-D23), and file:line citations
into eSim refer to the pinned checkout `d86c1891b4e1aced7ce84b910d6fba17025bd87c`
(eSim 2.6). Abbreviations used for eSim sources: IE = `Ubuntu/install-eSim.sh`,
IN = `nghdl/install-nghdl.sh`, TC = `src/maker/ToolchainCheck.py`,
CC = `src/maker/CosimConfig.py`.

Contents

1. Task 5 requirements and how they are met
2. Why eSim's toolchain is hard to manage
3. Architecture
4. The manifest
5. Observing a machine: locator, probes, state model
6. eSim's own doctor and its gaps
7. Use-emulating checks
8. Profiles, planner and executors
9. Configuration with rollback
10. Updates
11. Logging, JSON and exit codes
12. Evaluation
13. Testing
14. Limitations
15. Future work
16. Windows

## 1. Task 5 requirements and how they are met

| Requirement | Commands | What they do |
|---|---|---|
| **Install** | `esimtm plan --profile P`, `esimtm install --profile P` | Compute a dependency-ordered plan for the analog, digital or full profile and run it with apt and eSim's own installer. Asks first; `--dry-run`, `--yes`. (sections 8, 12.3) |
| **Update** | `esimtm check-updates`, `esimtm update` | Compare installed, apt-candidate and tested versions; update only within the tested maximum unless `--allow-untested`. `install` also repairs OUTDATED, BROKEN and WRONG_VARIANT tools. (section 10) |
| **Configure paths** | `esimtm config show`, `config apply`, `config rollback` | Show the paths eSim will use; repair `~/.nghdl/config.ini` (e.g. a lost `NGHDL_HOME`, `[COSIM]` pointing at an Icarus without libvvp); every write is snapshotted and reversible. (section 9) |
| **Check dependencies** | `esimtm status`, `status --deep`, `doctor`, `verify` | One state per tool, judged the way eSim itself resolves the tool, then each eSim flow ready or not, with the tool or config key in the way; `--deep` also uses each tool the way eSim does; `doctor` puts eSim's own doctor next to it. (sections 5-7) |
| **UI with a log** | every command; `esimtm log`, `--json` | Aligned text tables (a list under 80 columns), machine-readable JSON with a schema version, and a JSON Lines action log of every command and install step. (section 11) |

The task asks for at least install and version check. All five are met.

Design goals beyond the task text:

1. **Agree with eSim.** A tool is judged by the binary eSim would run,
   found the way eSim finds it, not by whatever is first on PATH.
2. **Be right where eSim's doctor is wrong, and prove it** with eSim's
   real flows as ground truth (section 12).
3. **Run on a fresh Ubuntu.** Python standard library only: nothing to
   `pip install`, which Ubuntu 24.04 blocks for the system Python (PEP 668).
4. **Never surprise the user.** Plans are shown before anything runs,
   changes are logged and reversible where possible, and esimtm never
   deletes a file that no package owns.

## 2. Why eSim's toolchain is hard to manage

- **ngspice must be eSim's own build.** eSim builds `nghdl-simulator`
  (ngspice 45.2 with XSPICE and an NGHDL delta, IN:270-365) and ships the
  `ghdl.cm` and `ivlng` code models with it. Ubuntu's `ngspice` package has no
  `ghdl.cm` on any release and no `ivlng` on 24.04. The build calls itself
  plain `ngspice-45`, and 26.04's apt ngspice is also 45.x, so the version
  cannot tell them apart. esimtm decides by provenance: where the binary
  really is and which code models sit next to it.
- **eSim does not look on PATH first.** It resolves ngspice as
  `$ESIM_NGSPICE`, then `<NGHDL_HOME>/install_dir/bin/ngspice` from
  `~/.nghdl/config.ini`, then PATH (CC:88-99), and Icarus through `[COSIM]`
  entries (CC:246-285). On a working install `iverilog` is not on PATH at all.
- **Icarus must be built with libvvp.** d_cosim loads `libvvp` at run time;
  apt's iverilog has none (IN:21-23).
- **The GHDL backend matters more than its version.** NGHDL links its VHDL
  server with `ghdl -e -Wl,ghdlserver.o`, which the mcode backend rejects.
  The backend is named on line 3 of `ghdl --version`. On 24.04 `ghdl-llvm`
  answers `--version` but cannot compile (`libLLVM-18.so.18.1` is missing),
  which is why eSim's installer falls back to `ghdl-gcc` (IN:250-258).
- **Verilator must be 5**, **KiCad 8 or 9** depending on the release
  (`KICAD_MIN_MAJOR`, IE:720-731), and the GUI needs eSim's venv with
  PyQt6, QtSvg and QScintilla (IE:869-884).
- **eSim runs from the tree its launcher points at**, not from `eSim_HOME`
  in `~/.esim/config.ini` (`src/maker/Appconfig.py:9-17`).

## 3. Architecture

```mermaid
flowchart TD
    CLI["cli.py<br/>status, doctor, verify, log, --json"] --> SNAP[take_snapshot]
    SNAP --> LOC["esim_locator.py<br/>where is eSim?"]
    SNAP --> PRB["probes.py<br/>observe each tool"]
    SNAP --> CLS["classifier.py<br/>one state per tool"]
    CLI --> DOC["doctor_adapter.py<br/>eSim's ToolchainCheck"]
    CLI --> VFY["verify/<br/>use-emulating checks"]
    CLI --> INST["installer.py<br/>plan, install"]
    CLI --> CFG["config.py<br/>config show / apply / rollback"]
    CLI --> UPD["updates.py<br/>check-updates, update"]
    CLI --> LOG["log.py<br/>actions.jsonl"]
    CLI --> PLAT["platform.py<br/>OS, WSL, root"]
    INST --> PLAN["planner.py<br/>states to ordered actions"]
    INST --> QUA["quarantine.py<br/>move aside, restore"]
    INST --> EXE["executors/<br/>apt, delegate, config_edit"]
    CFG --> EXE
    UPD --> EXE
    PRB --> RUN["runner.py<br/>the only place commands run"]
    PRB --> FS["hostfs.py<br/>read-only filesystem"]
    VFY --> RUN
    EXE --> RUN
    LOC --> FS
    CLS --> VER["versions.py<br/>parse and compare"]
    CLS --> MAN["manifest.py<br/>manifests/esim-2.6.toml"]
    PLAN --> MAN
    PLAN --> ADV["advice.py<br/>next steps"]
```

Two rules hold the design together. **Every external command goes through
`runner.py`** (a test fails if `subprocess` appears anywhere else in the
package), and **every file question goes through `hostfs.py`**. So the whole
pipeline runs unchanged against the real machine or against a recorded one
(`FakeRunner` + `FakeFS`), which is how the unit tests replay real tool
output from the reference images.

| Module | Responsibility |
|---|---|
| `runner.py` | Run an argv (never a shell) with `LC_ALL=C` and a timeout; start failures become rc 127/126/124; `stream()` for long installs. `FakeRunner` replays fixtures and fails loudly on an unknown command. |
| `hostfs.py` | `HostFS` and the in-memory `FakeFS` (with symlinks); an ELF integrity check for code models. |
| `platform.py` | os-release, WSL, root and `SUDO_USER`, dpkg lock, architecture; support level per release. |
| `manifest.py` | Load and validate `manifests/esim-2.6.toml`, naming the tool and key on any error; install order by Kahn's algorithm; profiles. |
| `versions.py` | `parse_version`, `compare` (tool versions), `debian_compare` (dpkg's algorithm). |
| `esim_locator.py` | Native, Flatpak, snap or AppImage eSim; launcher tree vs config tree; stale or mismatched config. |
| `probes.py` | Resolve each binary in eSim's order; PATH hits with dpkg owners; version output; tool facts. |
| `classifier.py` | One state per tool with reason and evidence; the version seam into `versions.py`. |
| `doctor_adapter.py` | Run eSim's `ToolchainCheck` from the found tree, isolated; parse saved doctor reports. |
| `verify/` | Seven use-emulating checks on esimtm's own inputs (`verify/data/`). |
| `advice.py` | One plain next step per problem state. |
| `planner.py` | Profile, states and observations to an ordered plan with exact commands. |
| `executors/apt.py`, `delegate.py`, `config_edit.py` | The only code that changes the machine: apt, eSim's `install-nghdl.sh`, and reversible ini edits. |
| `installer.py` | `plan` and `install`: refusals, confirmation, running the plan, rollback, checks afterwards. |
| `config.py` | `config show / apply / rollback` with snapshots. |
| `updates.py` | `check-updates` and `update`, capped at the tested maximum. |
| `log.py` | JSON Lines action log with rotation. |
| `cli.py` | Argument parsing, text and JSON output, exit codes. |

**Data flow of `esimtm status`.** `cli.main` loads the manifest (an invalid
manifest exits 2, naming the tool and key). `esim_locator.locate` reads
`/usr/bin/esim` and `~/.esim/config.ini` and asks `flatpak info`.
`probes.probe_all` visits the tools in install order: it resolves each
binary as eSim does, lists every PATH copy with its real path and `dpkg -S`
owner, runs the manifest's version command and keeps all of its output, and
gathers facts (GHDL backend and compile smoke, ngspice provenance and code
models, libvvp, the venv's PyQt6 imports). `classifier.classify` turns that
into states. The CLI prints a table (or JSON), writes one log record and
exits 0 if every tool is OK or TOO_NEW, else 1. `status --deep` also runs
the checks of section 7.

## 4. The manifest

`manifests/esim-2.6.toml` says what eSim 2.6 needs, tool by tool, and every
value carries a comment citing the eSim line or captured fixture it comes
from. Each limit is tagged in `limit_sources` as either stated by eSim
(`esim`) or chosen by esimtm from what was tested (`esimtm-choice`, D11).

| Key | Meaning |
|---|---|
| `binaries`, `version_cmd`, `version_regex` | what to run; group 1 of the regex is the version (searched over all lines) |
| `resolve` | eSim's lookup order, for the tools eSim does not take from PATH |
| `min_version` | a string, or a table per Ubuntu release (KiCad); `"none"` for no minimum |
| `tested_max`, `too_new_from` | newest tested; at or past `too_new_from` is TOO_NEW (`45.x` means the whole 45 series) |
| `check` | `version` (default), `presence` (make, gcc) or `venv-imports` (PyQt6) |
| `install_backend` | `apt`, `delegate` (eSim's installer) or `manual` |
| `packages` | apt packages per release, PPA, fallback and forbidden packages |
| `depends_on`, `backend_depends` | install-order edges; unknown names and cycles are rejected |
| tool-specific keys | e.g. `backend_regex`, `allowed_backends` (GHDL), `provenance_code_models` (ngspice), `requirement = "libvvp"` (Icarus) |

`[profiles]` lists the tools of each install profile (section 8). The loader
checks ten rules and rejects a bad manifest at load time; 16 broken
example files in `tests/data/manifests/` each break one rule.

## 5. Observing a machine

**Locator.** eSim's tree is the one `/usr/bin/esim` runs. The `eSim_HOME` in
`~/.esim/config.ini` is reported too, and a mismatch or a config naming a
deleted tree is flagged (ESIM_HOME_STALE), not treated as an error, because
eSim runs from the launcher's tree (eval F9 breaks no flow). With no eSim at
all, esimtm still manages the tools.

**Probes** gather facts only; they never decide. The important ones: the
binary eSim would run and where that choice came from (`env:`, `nghdl:`,
`cosim:`, `bundled`, `path`), every PATH copy with its dpkg owner, the whole
version output, the GHDL backend and a two-step compile smoke, the ngspice
code-model directory and whether its `ivlng`/`ghdl.cm` files are intact, the
lib dir and libvvp of eSim's Icarus, and the eSim venv's imports.

**State model.** Each tool gets exactly one state, most serious first:

| State | Meaning | Example (eval fault) |
|---|---|---|
| BROKEN | present but does not work | ghdl-llvm cannot load libLLVM (F4); truncated `ivlng.so` (F11); venv cannot import QtSvg (F13) |
| WRONG_VARIANT | present but the wrong kind | mcode GHDL (F2, F3); apt ngspice instead of eSim's build (F8); iverilog without libvvp (F5) |
| SHADOWED | the right tool is installed, but another copy runs first | an unowned `/usr/local/bin/verilator` ahead of apt's (F6) |
| MISSING | not found where eSim looks | F1, F10, F15 |
| UNKNOWN_VERSION | runs, but its version cannot be read | |
| OUTDATED | below `min_version` | Verilator 4 |
| TOO_NEW | past the tested maximum (warning only) | KiCad 10 (F7) |
| OK | | |

When several states apply, the most serious wins and the others are kept
in `also` (D13). Every state carries a reason in plain words and evidence:
path, real path, version, package and source.

**Per-flow readiness** (`flows.py`, plan C4). The manifest's `[flows]` table
lists what each eSim flow needs, from the flow tags of eSim's doctor
(TC:41-57) plus KiCad and the GUI. The flows are ngspice simulation, the
Verilog Verifier, d_cosim, NgVeri, NGHDL, KiCad netlisting and the eSim GUI.
An entry is a whole tool or one component of it, so a problem blocks only
the flows that use the broken part:

| Component | Used by | From eSim's code |
|---|---|---|
| `ngspice-nghdl:binary` (the ngspice eSim runs) | simulation, NGHDL, d_cosim | TC:166 |
| `ngspice-nghdl:ghdl.cm` | NGHDL | TC:204 |
| `ngspice-nghdl:ivlng` (and ngspice >= 44) | d_cosim | TC:192, CC:9 |
| `iverilog:binary` | Verifier, d_cosim | TC:219, TC:230 |
| `iverilog:libvvp` | d_cosim | CC:316-338 |
| `python-pyqt6:qt` (PyQt6 imports) | GUI | IE:869-884 |
| `python-pyqt6:pip` (hdlparse) | NgVeri | src/maker/ModelGeneration.py:51 |

NgVeri never runs ngspice: it runs Verilator, then `make` and `make install`
in `<RELEASE>/src/xspice/icm` (ModelGeneration.py:2066-2240). That RELEASE
tree is checked through `~/.nghdl/config.ini` (section 9). Which component a
problem is in comes from facts the probes and checks already gather: the code
models present and intact, libvvp, and which venv imports failed. A problem
that cannot be placed blocks every flow that needs the tool. `status` and
`doctor` name the tool, the component and any config problem in the way.
Before the final audit this map was per tool, which cost 24 flow-level false
alarms (section 12.5).

## 6. eSim's own doctor and its gaps

eSim 2.6 ships a doctor (`esim --doctor`, TC). esimtm does not copy it: it
runs it through `doctor_adapter.py` (imported from the found tree, with
`sys.path`, `sys.modules` and `HOME` restored afterwards) and shows its
verdict next to esimtm's in `esimtm doctor`, marking disagreements. The
doctor never changes an esimtm verdict: the evaluation measured identical
results with and without it in 51 of 51 runs.

Phase 1 measured the doctor against ground truth (section 12.1) and found
seven gaps, each reproduced by a fault (`docs/doctor-gaps.md`):

| Gap | What the doctor does | Fault | What esimtm reports |
|---|---|---|---|
| G1 | reads only line 1 of `ghdl --version` (TC:94-100, TC:286-287), so it never sees mcode | F2, F3 | WRONG_VARIANT |
| G2 | does not notice a `/usr/local` GHDL shadowing the apt one | F2 | SHADOWED, kept in `also` |
| G3 | never asks GHDL to compile | F4 | BROKEN (compile smoke, `-Wl` link check) |
| G4 | prints versions but never compares them | F6, F8 | OUTDATED, kept in `also` |
| G5 | checks a code model's name, not its content | F11 | BROKEN (ELF check, dlopen check) |
| G6 | blames a lost `NGHDL_HOME` on a missing build and says reinstall | F8 | names the config line; `config apply` / `install` restore it, no rebuild |
| G7 | has no GUI toolkit check | F13 | BROKEN (venv imports) |

## 7. Use-emulating checks

A probe asks a tool for its version; a check makes it do eSim's job.
`src/esimtm/verify/` has one check per tool, each copying eSim's own use of
it, on tiny inputs written for esimtm (`verify/data/`; never eSim's examples
or the oracle's inputs), in a temporary directory, 30 s per command:

| Check | What it does | eSim use it copies |
|---|---|---|
| ngspice | batch RC transient; v(out) from `wrdata` within 1% of 5(1-e^-t/τ) at 1 and 2 ms | every simulation |
| codemodels | `codemodel ghdl.cm` in the resolved build, judged from ngspice's output (it exits 0 even when loading fails); dlopen `ivlng.so` in a child process | spinit loading the `.cm` files; d_cosim |
| ghdl | `ghdl -a`, `gcc -c stub.c`, `ghdl -e -Wl,stub.o` | NGHDL linking ghdlserver.o (`nghdl/src/model_generation.py:1221`) |
| verilator | NgVeri's flags, then `make -f Vcounter.mk Vcounter__ALL.a` | `src/maker/ModelGeneration.py:2099-2160` |
| icarus | `iverilog` + `vvp` with eSim's `LD_LIBRARY_PATH`; dlopen libvvp | the Verifier, d_cosim |
| kicad | `kicad-cli sch export netlist --format kicadxml` on a one-resistor schematic | `src/kicadtoNgspice/KicadNetlister.py:285` |
| python | the venv's PyQt6.QtWidgets, QtSvg and Qsci imports | the GUI |

`esimtm verify` shows each check; `status --deep` turns a failed check into
BROKEN with the check's message (the earlier state stays in `also`);
`install` runs the profile's checks at the end. Messages name the cause, for
example "this GHDL (mcode backend) cannot link objects with -Wl, which NGHDL
needs for ghdlserver.o" or "loading …/ivlng.so crashed with SIGBUS (the file
is damaged or truncated)". All seven take about 1.5 s on a healthy machine (`status --deep`, probes
included, 1.6 s median).

**Gate 7 and the freeze.** Every check passes on the healthy images and on
the three faults that break nothing, and on each of the 12 flow-breaking
faults the matching check fails (`eval/gate7/results.md`). The code was then
tagged `checks-frozen`, before any evaluation; every later change to checks,
probes or classifier is listed in `docs/check-changes.md`, each followed by a
Gate 7 rerun with identical verdicts.

**An optional KiCad editor check** (`--gui`, D23). The `kicad` check above
uses only `kicad-cli`. With `status --deep --gui` or `verify --gui`, the
`kicad-gui` check also opens a schematic in eeschema under Xvfb, as eSim opens
one (`eeschema <file>`, `src/projManagement/Kicad.py:92`), with a throwaway
copy of the user's KiCad settings, and checks that the `eSim_*` rows of the
symbol library table resolve for the KiCad series that runs. On real machines
it passes on the healthy image and fails on F7 (KiCad 10 has no library table)
and F14 (an `eSim_Analog` row KiCad cannot find); it is skipped without
`xvfb-run` and `xwininfo` (`eval/results/kicad-gui.md`). It is optional
because the evaluation's flows do not use the schematic editor, so in the
default set it would count F7 and F14 as false alarms. Both KiCad checks run
`kicad-cli` with a throwaway `KICAD_CONFIG_HOME`, because every `kicad-cli`
call rewrites `kicad_common.json` in the user's KiCad settings.

## 8. Profiles, planner and executors

**Profiles** (D15, manifest `[profiles]`). eSim's installer has none, so
esimtm groups the tools by the eSim flows that need them, using the flow
tags of eSim's own doctor (TC:41-49):

| Profile | Tools that must end up OK | For |
|---|---|---|
| analog | kicad, ngspice-nghdl | draw a schematic, simulate it |
| digital | analog + ghdl, verilator, iverilog, make, gcc | NGHDL, NgVeri, the Verifier, d_cosim |
| full | digital + python-pyqt6 | eSim's GUI venv |

A tool's dependencies join the plan only when the tool itself needs an
action. Since eSim's ngspice comes only from `install-nghdl.sh`, which also
installs Verilator, GHDL and Icarus, `analog` on an empty machine installs
those too; on a machine where ngspice works, `analog` ignores a broken GHDL.

**Planner** (`planner.action_for`): MISSING and OUTDATED become *install*;
BROKEN becomes *reinstall* (a GHDL that cannot compile gets `ghdl-gcc`);
WRONG_VARIANT becomes *switch-variant* (purge `ghdl-mcode`; rebuild eSim's
ngspice or Icarus with eSim's installer); a lost `NGHDL_HOME` with the build
intact becomes *fix-path*, a backed-up config edit; SHADOWED and
UNKNOWN_VERSION become *manual* suggestions; TOO_NEW becomes
*approval-needed* and is never acted on. A file that no package owns is never
deleted: with `--quarantine-unowned` (D22, `quarantine.py`) the manual step
for an unowned PATH binary in front of a packaged copy becomes a *quarantine*
action that moves the file to `~/.esim-tm/quarantine/<time>/` with its mode,
owner and SHA-256, and `esimtm quarantine restore` puts it back byte for byte. Actions follow the manifest's
install order, and the two tools `install-nghdl.sh` builds share one run.
Each action lists its backend, whether it needs sudo or the network, the
download size (from `apt-get install --print-uris`, which needs no root),
and the exact commands.

**Executors.** apt runs as `sudo env DEBIAN_FRONTEND=noninteractive
NEEDRESTART_MODE=l apt-get -o DPkg::Lock::Timeout=120 …` (sudo would drop the
variable; Phase 1 found debconf then reading the installer's input), with
one `apt-get update` per run and the KiCad PPA only where the manifest says
(24.04). eSim's `install-nghdl.sh --install` runs as the user after checking
make, gcc and 2 GB of free space, with its output saved under
`~/.esim-tm/logs/`. Config edits are line-based, backed up and atomic.

**Install flow.** Refuse (exit 4) on a release that is not an install
target, as root without `--allow-root`, or with no terminal and no `--yes`.
Show the plan; `--dry-run` stops there. Ask, then run the actions in order,
logging each start and end. On a failed step stop, roll back this run's
config edits, print the failing command and exit 3. Otherwise probe again,
run the profile's checks, and exit 0 if every profile tool is OK, else 1.
Ctrl-C during a step is handled like a failed step: the config edits are
rolled back and the exit code is 3 (tested with a real SIGINT while apt
waits on a held dpkg lock, `eval/audit/functional.py`).

A new eSim venv (`~/.esim/env`, `--system-site-packages`) also gets eSim's
pip pins (watchdog, hdlparse, sandpiper-saas, volare; IE:87-93), each
installed on its own; a failure only warns, as in eSim's installer
(IE:857-866). Before the audit the planner skipped them, so NgVeri, which
imports hdlparse, failed after a full install from nothing (section 12.3).
An existing venv is checked too: the venv probe imports the manifest's
`pip_import_checks` (hdlparse) as well as PyQt6, so a venv that lost
hdlparse is BROKEN (held-out HO5). Its repair pip-installs just that pin and
reinstalls no apt package. `install` also writes `~/.esim/config.ini` when it
is missing or has no `eSim_HOME` and the eSim tree is known (section 9). It
shows this in the plan, snapshots first, and makes the same changes as
`config apply`.

## 9. Configuration with rollback

`esimtm config show` prints every key of `~/.esim/config.ini` and
`~/.nghdl/config.ini` (as written and as eSim reads it), the problems in
each, and the binary eSim will run for each tool with where that came from.

`config apply` repairs `~/.nghdl/config.ini` to what eSim's installer would
have written, for the parts that are on disk (D16): `NGHDL_HOME` when it is
missing or names no build (eval F8), `DIGITAL_MODEL` and `RELEASE` when
missing, `[SRC] SRC_HOME` and `LICENSE` when missing and the eSim tree is
known (IN:441-443), and `[COSIM]` pointed at eSim's own Icarus when the
resolved one has no libvvp or a path is gone (F5).

**Which problems block a flow.** eSim's NGHDL and NgVeri read `NGHDL_HOME`,
`DIGITAL_MODEL`, `RELEASE`, `SRC_HOME` and `LICENSE` with `ConfigParser.get`
and no fallback (nghdl/src/model_generation.py:48-51, src/maker/NgVeri.py:78-81),
so a missing or unreadable key stops them, and they build in the directories
`DIGITAL_MODEL`, `RELEASE` and `SRC_HOME` name. A missing `LICENSE` file is
not a problem: eSim only prints it and treats a missing file as non-fatal
(nghdl/src/ngspice_ghdl.py:90-95). `[COSIM]` values that point nowhere are
skipped by eSim's resolver (CC:246-258), so they are notes. These problems
block the nghdl and ngveri flows in `status` and `doctor`, set exit code 1,
and appear in `--json` as `config_problems`. Before the audit only
`config show` reported them; section 12.6 shows what that cost. A value the user set that still works
is never replaced. `~/.esim/config.ini` is only checked (a stale `eSim_HOME`
breaks no flow), unless `--set eSim.eSim_HOME=TREE` is given.

Before any write both files are snapshotted to
`~/.esim-tm/snapshots/<UTC time>/` with their SHA-256 and mode (the newest 10
are kept). After the write the tools are probed again; if a tool that was
healthy no longer is, the snapshot is restored and the exit code is 3.
`config rollback [ID]` restores a snapshot byte for byte, after saving the
current files as a new snapshot, so a rollback can itself be undone. A file
esimtm may not write (typically root-owned from an old `sudo` run) is
reported with the `chown` that fixes it; esimtm never escalates by itself.

## 10. Updates

`esimtm check-updates` compares, for each apt-installed tool, the installed
version, apt's candidate and the manifest's tested maximum, and reports
up-to-date, update-available, update-beyond-tested (e.g. KiCad 10 while 9.x
is the newest tested) or not-managed (ngspice and Icarus, which eSim builds
from source). `esimtm update` installs only versions within the tested
maximum (D17), using the same test as the TOO_NEW state
(`classifier.beyond_tested`), pinning `pkg=version` when apt's candidate is
too new but a tested version exists. It never downgrades; `--allow-untested`
lifts the ceiling for one run.

## 11. Logging, JSON and exit codes

Every command appends one record to `~/.esim-tm/actions.jsonl`
(`$ESIMTM_HOME` overrides the directory): time, arguments, a platform
summary, the eSim location, each tool's state and the exit code, plus a
start and an end record for every install action. The environment is never
logged. The file rotates at 1 MB and keeps 3 files. `esimtm log --tail N`
shows it.

`--json` prints a stable document with `"schema_version": 1` for every
command (`docs/json-schema.md`; examples in `tests/golden/`). Text output is
an aligned table that moves reasons under each row when space is short and
switches to a list under 80 columns; colour only on a terminal without
`NO_COLOR`.

| Exit code | Meaning |
|---|---|
| 0 | all OK (TOO_NEW counts as OK: it is a warning) / done / nothing to do |
| 1 | problems found (a tool, or a config problem that blocks a flow), updates available (`check-updates`), or a tool still not healthy after install or update |
| 2 | usage error, invalid manifest |
| 3 | a change failed or was interrupted (Ctrl-C); this run's config edits were rolled back |
| 4 | refused: not an install target (non-x86_64, an unsupported OS), root without `--allow-root`, no terminal without `--yes`, no write access to eSim's Windows tree, or declined |

## 12. Evaluation

### 12.1 Ground truth: the oracle

`eval/oracle.sh` runs eSim's real flows headless in a reference container:
simulation (two eSim example circuits, values within 1% of the healthy
run), NGHDL (load `ghdl.cm`, build and simulate a VHDL inverter as the NGHDL
GUI does), d_cosim (a counter through iverilog and ivlng), NgVeri (eSim's
`ModelGeneration` builds a Verilog flip-flop), KiCad (netlist export of an
example schematic) and the GUI (the venv imports, then `esim` runs offscreen
for 12 s). It never imports esimtm and never runs eSim's doctor.

Two properties of the oracle, found in the final audit: it is **single-shot
per container** (a second NgVeri build of the same model blocks on eSim's
modal "symbol already exists" warning, `maker/createkicad.py:78`), so every
evaluation run calls it once in a fresh container; and its NgVeri and GUI
flows find eSim through the `/usr/bin/esim` launcher, which only eSim's own
installer creates. On a machine where esimtm installed the toolchain next to
a downloaded eSim tree, NgVeri is run directly against the tree instead
(`eval/run_install.sh`, section 12.3), and the GUI flow cannot be judged.

The **development set** is 17 cases in `eval/faults/`: two healthy (H0, and
H1 with an extra harmless ngspice copy) and 15 faults, each reproducing a
failure mode documented in eSim's installer or code. 12 of the faults break
at least one flow; F7 (KiCad 10), F9 (stale `eSim_HOME`) and F14 (an old
library-table row) break none and so test for false alarms.

### 12.2 Detection on the development set

Every checker ran on every case **3 times, each in a fresh container**,
scored against the oracle (`eval/score.py`; results in
`eval/results/dev.md`, rerun with `eval/run_eval.sh`). *Caught* means the
culprit tool was flagged with the right cause (for F8 the reason must name
the lost `NGHDL_HOME`); *vague* means something else was flagged; a crash is
never a detection. A flag that the checker also raises, with the same
reason, on the healthy machine is noise, not a detection; it still counts as
a false alarm on a harmless case. That only affects B0, whose "iverilog not
on PATH" appears on every machine; the rule was added in the final audit and
moved B0's noise-only verdicts from vague to missed. No case gave different
results across the 3 runs, and a full rerun in the final audit reproduced
every table exactly.

| Checker | Caught (of 12) | Vague | Missed | False alarms (of 5) |
|---|---|---|---|---|
| B0 naive: `which` + `--version` + manifest minimum | 4 | 1 | 7 | 5 |
| B1 the 2025 intern tool's detection rules (re-implemented approximation) | 1 | 0 | 11 | 0 |
| B2 eSim's own `esim --doctor` | 5 | 1 | 6 | 0 |
| **esimtm `status --deep`** | **12** | **0** | **0** | **0** |
| esimtm `status` (no use-emulating checks) | 12 | 0 | 0 | 0 |
| esimtm, gap rules G1-G7 off | 11 | 1 | 0 | 0 |
| esimtm, gap rules off and no checks | 5 | 1 | 6 | 0 |
| esimtm, provenance off | 11 | 1 | 0 | 0 |
| esimtm with the doctor adapter | 12 | 0 | 0 | 0 |

What the ablations show: the gap rules and the use-emulating checks each
catch these faults on their own; with both off, esimtm falls to the
doctor's level (5 of 12). Without the gap rules or without provenance,
esimtm still flags F8's ngspice but no longer names the lost `NGHDL_HOME`,
so the cause is wrong. B0's five false alarms all come from "iverilog not on
PATH", which is normal on a working eSim install. B1 is re-implemented from
`github.com/Autumn-21/eSim-Tool-Manager` (`Ubuntu-Standalone/`, file:line
cited in `eval/baselines/b1.py`) because that tool is a GUI; it re-checks
only ngspice and KiCad live and reads the rest from a state file written at
install time.

### 12.3 Repair, idempotency and install

For every flow-breaking fault, `esimtm install --profile full --yes` ran in
a fresh container, then the oracle, then a second install:

- **10 of 12 repaired**: the oracle passes every flow afterwards. Most take
  4-40 s; F1, F5, F11 and F12 take about 2 minutes because eSim's
  simulator is rebuilt.
- **F2 and F6 are not repaired by default**: the culprit is a file no
  package owns (`/usr/local/bin/ghdl`, `/usr/local/bin/verilator`). esimtm
  names it as a manual step and leaves it; install exits 1. With
  `--quarantine-unowned` (D22) both are repaired, 12 of 12: the file is moved
  to `~/.esim-tm/quarantine/`, and after `quarantine restore` the fault is back
  (judged by the fault's own closing checks and `status --deep`, because a
  second oracle run in one container fails even when healthy:
  `eval/results/raw/oracle-twice-control.log`).
- **Every second install planned nothing** and every action was logged once.

From an empty machine (`eval/install/results.md`): the analog profile in
4 min 30 s on Ubuntu 24.04 (Gate 6) and 5 min 14 s on 26.04, and the full
profile in about 5 to 6 minutes on both 24.04 and 26.04; about half of that
is eSim's own simulator build. After a full install next to a downloaded
eSim tree, every tool is OK, eSim's own doctor reports "All checks passed",
and the oracle's simulation, NGHDL, d_cosim and KiCad flows pass. The final
audit ran eSim's NgVeri pipeline on the tree as well (the oracle reaches
NgVeri only through eSim's launcher). It found two gaps that esimtm and
eSim's doctor had both missed: the new venv lacked eSim's pip packages
(`hdlparse`), and `~/.esim/config.ini` did not exist. Both are fixed
(sections 8 and 9; D18, D19), and `eval/install/results.md` has the run
after the fixes.

**Runtime** on a healthy machine (median of 5, last full regression):
`esimtm status` 0.8 s, `esimtm status --deep` 1.6 s.

### 12.4 Held-out faults

*The table and counts below are the held-out run as it was, before the final
audit's venv check change; they are kept in `eval/results/before-check-change/`.*

Six further faults (`eval/faults/heldout/HO1-HO6`), each from a public
report of a real eSim failure not covered by F1-F15, ran once in fresh
containers with every checker, then the oracle:

| Fault | Report | Oracle | esimtm `--deep` | eSim doctor |
|---|---|---|---|---|
| HO1 stale `~/.nghdl` after reinstalling elsewhere | [eSim issue 229](https://github.com/FOSSEE/eSim/issues/229) | breaks dcosim, nghdl, ngveri | caught | caught |
| HO2 `ngspice` not on PATH, build intact | [Spoken Tutorial forum 1896](https://forums.spoken-tutorial.org/question/1896/bash-ngspice-command-not-found/) | breaks nothing | quiet (correct) | quiet |
| HO3 temp directory not writable | [eSim issue 261](https://github.com/FOSSEE/eSim/issues/261) | oracle cannot run: no ground truth | not scored | not scored |
| HO4 no gcc on PATH | [eSim issue 648](https://github.com/FOSSEE/eSim/issues/648) | breaks nghdl, ngveri | caught | caught |
| HO5 hdlparse missing from eSim's venv | [eSim PR 584](https://github.com/FOSSEE/eSim/pull/584) | breaks ngveri | **missed** | missed |
| HO6 GHDL not installed | [FOSSEE forum 1462](https://forums.fossee.in/question/1462/) | breaks nghdl | caught | caught |

On the four scored faults esimtm caught 3 and missed 1, with no false alarm
on HO2; eSim's doctor also caught 3 of 4; B0 caught 2 with a false alarm on
HO2 (its third "catch" before the noise rule was its everyday "iverilog not
on PATH" flag). The miss, HO5, is real: esimtm checks the venv's PyQt6 imports but not
eSim's pip packages, and `hdlparse` is one of them.

**After the check change** (`docs/check-changes.md`): the venv probe now
imports hdlparse, and the rerun catches HO5, so esimtm catches 4 of 4. That is
not a held-out measurement: the change was made after HO5 was seen.

**Caveats, stated plainly.** These faults were chosen after the
`checks-frozen` tag, but by the same author who wrote esimtm, from public
reports, and each is a Linux reconstruction of its report (the script
header says how close). The culprit each checker had to name was fixed in
`eval/score.py` before the first run. That is weaker than faults written by
someone who never saw esimtm, so the held-out results are reported apart
from the development set and with one run each. For HO6 the forum page
could not be fetched when the fault was written, and its error text comes
from a search engine's copy.

### 12.5 Per-flow readiness against the oracle

Plan C4 is scored per flow against the oracle's verdict for that flow, over
17 cases x 3 runs x 6 flows (`eval/results/dev.md`). esimtm reports flows
itself. The baselines report tools, so for them a flow counts as predicted
broken when a tool it needs (manifest `[flows]`) is flagged.

| Checker | broken, predicted broken | broken, predicted ready | ready, predicted broken | ready, predicted ready |
|---|---|---|---|---|
| esimtm, per tool (before the final audit) | 51 | 0 | 24 | 231 |
| **esimtm, per component (now)** | **51** | **0** | **0** | **255** |
| B0 naive | 30 | 21 | 42 | 213 |
| B1 2025 tool | 9 | 42 | 0 | 255 |
| B2 eSim's doctor | 30 | 21 | 9 | 246 |

Per tool, all 24 false alarms came from four faults (F1, F8, F11, F12), in
which esimtm correctly blames eSim's ngspice while the defect touches only
some of the flows that use it: a truncated `ivlng.so` breaks d_cosim, not
plain simulation. The per-component map (section 5) removes all 24 without
losing any of the 51 broken flows. Each mapping comes from eSim's source,
but the change was made knowing these 24 cases, so the after count is not
an unbiased measure. The baselines' rows moved too (for example the doctor's
33/18/15/240 before). Their flags are unchanged, but their tool-to-flow map
follows the manifest, which no longer lists ngspice for NgVeri.

On the held-out faults (one run each, every flow the oracle judged), esimtm
went from 5 broken flows predicted, 2 missed and 1 false alarm to 7, 0 and 0.
The first rerun after the component map still had 2 false alarms there, and
both became fixes: in HO1 a moved NGHDL build is WRONG_VARIANT by provenance,
but the deep checks show it simulates and loads both code models, so it now
blocks no flow itself (the stale `NGHDL_HOME` is a config finding). In HO5
the `python` check, which reuses the probe's imports, had been read as a
PyQt6 problem. Being found on held-out faults, these numbers are not
held-out measurements either.

### 12.6 Generated config faults (ConfErr-style, plan H4)

`eval/mutations.py` generates mutations of `~/.nghdl/config.ini` from the
file eSim's installer wrote in the full image, with three operator classes
(ConfErr): per key (delete, misspell the name, point the value at a path
that does not exist), per section (delete, misspell the header) and per
file (empty, missing, unparseable). That gives 33 mutations, each run once
in a fresh container with the oracle. The scoring rule was fixed in the
script before the first run.

| Run | breaking | harmless | esimtm detected | of which names the config | esimtm false alarms | eSim's doctor |
|---|---|---|---|---|---|---|
| first run | 27 | 6 | 9 | 0 | 0 | 16 |
| after the config fix | 27 | 6 | 26 | 20 | 0 | 16 |
| **after the oracle fix (now)** | **26** | **7** | **26** | **20** | **0** | **16** |

B0 and B1 detect none.

The first run (`eval/results/mutations-before-fix.md`) showed that `status`
ignored the config problems `config show` already knew about, and that the
checks did not cover the keys eSim's NGHDL and NgVeri read with no fallback.
The fix (section 9, D18) was derived from eSim's source, not from the
mutation results, but it was prompted by this set, so the after-fix count is
not an unbiased measure. The one mutation esimtm still "missed",
`[COSIM] IVERILOG_LIB` pointing nowhere, turned out to be an oracle error.
eSim skips a non-directory value and falls back to `<iverilog prefix>/lib`
(`CosimConfig.iverilog_libdir()`, CC:319-338). In a real container eSim's own
`test_dcosim_simulation.py` gave the same 7 passes with and without the bad
value. The oracle had used the value as written. It now resolves it as eSim
does, which changes no development or held-out verdict: F5, the only fault
that touches `[COSIM]`, points at a real directory. That mutation now breaks
nothing.

## 13. Testing

- **Recorded machines.** `tools/capture_fixtures.py` records command output
  from the reference images, including the exact commands the probes run.
  `tests/corpus.py` rebuilds a fake machine from those captures, so unit
  tests run the real pipeline on real tool output, offline, in seconds.
- **Specifications.** `tests/test_versions.py`, including agreement with real
  `dpkg --compare-versions` on 5,000 seeded random pairs.
- **Truth tables.** One machine per classifier state; one test per doctor gap.
- **Golden output.** CLI text and JSON (`tests/golden/`) and plans for 15
  machines (`tests/golden/plan/`).
- **Executors.** Exact argv with FakeRunner; refusals, confirmation, fallback,
  failure and rollback of `install`, `config` and `update`.
- **Gates in Docker.** `make gate3` (real probes in 4 images and 7 faults;
  88 of 88 tool states as written down beforehand), `make gate7` (the
  checks on every fault), `make demo`, and the evaluation (`eval/run_eval.sh`).
- **Failure modes and integration.** `eval/audit/functional.py` runs 28
  scenarios of the real CLI, each in a fresh container (bad manifests, a
  dependency cycle, unwritable or corrupt logs, corrupt or missing config
  files, no terminal, root, a held dpkg lock, no network, Ctrl-C, low disk
  space, `--json` for every command checked against the schema); all pass.
  `eval/audit/integration.sh` runs every command in one container on F8,
  with the oracle at the end; all six flows pass. Results:
  `docs/verification.md`.
- **Numbers.** 551 tests pass (`make test`), plus 18 Docker tests
  (`make test-docker`); branch coverage of `src/esimtm` is 92% (`make cov`; the Windows-only registry and 7-Zip paths cannot run on Linux).

The reference images are `docker/*.Dockerfile`: empty Ubuntu 24.04 and
26.04, an analog-only 24.04 and a full eSim 2.6 install made by eSim's own
installer.

## 14. Limitations

- **F2 and F6 are manual unless asked.** esimtm never deletes a file no
  package owns, so a stray `/usr/local/bin/ghdl` or Verilator 4 is reported
  with the exact path to remove; only `--quarantine-unowned` moves it aside,
  reversibly (D22).
- **Only the pip packages eSim imports are checked** (hdlparse). watchdog is
  optional in eSim, and sandpiper-saas and volare are run as commands, so a
  venv without them is reported OK.
- **The final fixes were prompted by the evaluation**: the venv check by
  HO5, the component map by the 24 flow-level false alarms, the config rules
  and the oracle fix by the mutation set. The numbers after them are
  therefore not unbiased; the earlier results are kept next to them.
- **Ubuntu 24.04 is the main target.** 26.04 is installed and tested from an
  empty image; 23.04 and 25.04 are detect-only; other systems, macOS
  included, are read-only. Windows 10/11 x64 is supported (section 16).
- **The KiCad editor is checked only with `--gui`** (D23). The default KiCad
  check and the oracle use `kicad-cli` netlist export only, so F7 and F14
  break no tested flow; the optional `kicad-gui` check catches both
  (`eval/results/kicad-gui.md`). It cannot read KiCad's dialogs, so a
  library KiCad fails to parse is not reported.
- **The checks are small.** They use each tool on a tiny input; a fault that
  only appears on large designs would pass them.
- **Rollback covers config edits**, not apt: packages installed before a
  failure stay installed, as with apt itself.
- **ngspice and Icarus need an eSim tree** to be (re)built, because they come
  from eSim's own installer (found automatically, or given with `--esim-home`).
- **Some faults are emulated**: F6's Verilator 4 is a shim with a real 4.038
  banner; the held-out faults are reconstructions of their reports.
- **Same-author evaluation**: the development faults, the held-out faults,
  the mutation operators and the tool share an author (section 12.4), and the
  config fix was prompted by the mutation set (section 12.6).
- **The oracle is single-shot per container**, and it reaches NgVeri and the
  GUI only through eSim's launcher (section 12.1).
- **The non-x86_64 refusal** is tested by unit tests only; no such machine
  was available.
- **Windows** (section 16): esimtm does not build eSim's custom ngspice, the
  libvvp Icarus or MSYS2, and a real Windows install was tested only on CI
  runners (`windows-latest`; green at 6f5bd2b, as reported by the owner).

## 15. Future work

- **Report the doctor gaps upstream after submission** (D10), starting with
  G1: one line in `ToolchainCheck._check_ghdl` (search the whole
  `ghdl --version` output for the backend) fixes the mcode miss for every
  eSim user. G3-G7 have small, separate fixes, and esimtm's checks show what
  each would test.
- A held-out set written by someone who has not seen esimtm.
- Parse the symbol libraries in the `kicad-gui` check (it resolves files only).

## 16. Windows (D21)

eSim 2.6 on Windows is one bundled install tree, not a set of packages
(`docs/windows-notes.md`, with citations). So the Windows support is a second
*source* of facts and actions behind the same pipeline, not a second program.

- **Shared:** the manifest's tools, profiles, flows and version rules; the
  state model; the per-flow readiness; the use-emulating check inputs;
  rendering, `--json`, exit codes and the action log; the planner's Plan
  and Action types and the install runner.
- **Windows-only modules:** `windows.py` locates eSim's tree (`--esim-home`,
  `%ESIM_HOME%`, `~/.esim` `eSim_HOME`, `C:\FOSSEE\eSim`) and resolves each
  tool as eSim's launcher and CosimConfig do on Windows (PATHEXT, `.exe`,
  `ivlng.dll`, libvvp in `bin\`, MSYS_HOME). It classifies with the shared
  version rules and reports the flows the install cannot run as not
  available. `windows_verify.py` holds the checks (three Windows twins, the
  portable ones reused). `windows_install.py` is the `download` backend:
  eSim's pinned file, verified, staged, swapped in. `windows_config.py` holds
  config and check-updates. `manifests/esim-2.6-windows.toml` and an
  unchanged copy of eSim's `deps-manifest.json` hold the Windows data.
- **Paths** are composed with `pathlib.PureWindowsPath`, and files and commands
  go through the host's fs and runner. So the Windows code runs on Linux
  against fake Windows machines (`tests/test_windows.py`), and on Linux the
  Windows modules are never imported.
- **Not done by esimtm on Windows:** compiling eSim's custom ngspice (d_cosim,
  ghdl.cm) or the libvvp Icarus (about an hour in MSYS2,
  `build-windows.ps1:168`), and installing MSYS2. eSim's installer does those.
  Without them the flows they serve are reported as not available.
- **Tested:** the read-only commands on a real Windows 11 host
  (`docs/demo/windows-host.txt`); the rest on fake Windows machines
  (`tests/test_windows.py`) and on GitHub Actions `windows-latest`, where
  `windows-integration` installs the analog profile from eSim's pins, then runs
  `status --deep`, `verify`, a second no-op install and a registry
  apply/rollback. CI was green at 6f5bd2b, as reported by the owner
  (`docs/verification.md` section 2a).

## Appendix: where things are

| Path | What |
|---|---|
| `src/esimtm/` | the tool |
| `manifests/esim-2.6.toml` | what eSim 2.6 needs, with citations |
| `docs/decisions.md` | decisions D1-D23 |
| `docs/doctor-gaps.md` | the doctor audit (G1-G7) |
| `docs/json-schema.md` | the JSON output |
| `dev-notes/guides/*.md` | developer guides: how each part works, a traced example, FAQ |
| `docs/demo/` | real command output from the reference images |
| `eval/` | oracle, faults, gates, baselines and the evaluation |
| `fixtures/` | recorded command output from the reference images |
| `docker/` | the reference images |
