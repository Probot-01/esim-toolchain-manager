# esimtm

esimtm is a tool manager for [eSim](https://esim.fossee.in/) 2.6, the open
circuit simulator from FOSSEE, on Ubuntu and Windows. It **checks** that the
outside tools eSim needs are installed and right, **installs** or **repairs**
the ones that are not, **updates** them safely, and **fixes eSim's config
files**, and it can undo its config changes. It was written for FOSSEE eSim
Task 5.

**Read next:** [How it works](#how-it-works-in-plain-words) ·
[Your first 5 minutes](#your-first-5-minutes) ·
[Common tasks](#common-tasks) · [Command reference](#command-reference) ·
[Windows](#windows) · [Design document](docs/design.md) ([PDF](docs/design.pdf)) ·
[All documentation](docs/README.md)

## The problem it solves

eSim is not one program. To simulate a circuit it calls other programs:

| Tool | What eSim uses it for |
|---|---|
| ngspice (eSim's own build, "NGHDL") | runs every simulation; its add-ons `ghdl.cm` and `ivlng` connect VHDL and Verilog |
| KiCad | draws the schematic and turns it into a netlist |
| GHDL | compiles VHDL models (NGHDL) |
| Verilator | turns Verilog into C++ models (NgVeri) |
| Icarus Verilog | runs Verilog with ngspice (d_cosim); it must be built with `libvvp` |
| make, gcc | build those models |
| Python with PyQt6 | eSim's own window |

Each must be the **right build**, not just any version. A machine can have
"a GHDL" and "an ngspice" and still fail the moment you simulate: the GHDL may
be the wrong kind (mcode cannot link the way NGHDL needs), or eSim may pick up
the system ngspice instead of its own because one line in
`~/.nghdl/config.ini` is missing. eSim's own checker (`esim --doctor`) misses
several of these cases ([`docs/doctor-gaps.md`](docs/doctor-gaps.md)).

esimtm looks at each tool **the way eSim finds and uses it**, says exactly
what is wrong, and fixes it, after showing you the plan.

## How it works, in plain words

```
  esimtm status / install / update / config
         |
  1. FIND      where is eSim? which ngspice, GHDL, ... would eSim run?
         |     (same search order as eSim; reads ~/.nghdl/config.ini too)
  2. LOOK      ask each tool its version; who installed it (apt package or not)
         |
  3. TRY       (status --deep, verify) use each tool on a tiny job, as eSim does:
         |     simulate an RC circuit, compile VHDL, build a Verilog model, export a netlist
  4. JUDGE     one state per tool: OK, MISSING, OUTDATED, TOO_NEW, WRONG_VARIANT,
         |     SHADOWED, BROKEN, UNKNOWN_VERSION; then "can you use this eSim feature?"
  5. PLAN      install/repair: an ordered list of steps, with the exact commands
         |
  6. ASK       shows the plan and waits for "y" (or --yes); nothing changes before that
         |
  7. DO        apt, eSim's own installer script, or a config edit (backed up first)
         |
  8. CHECK     looks again and prints the new state
         |
  9. LOG       every command and step goes to ~/.esim-tm/actions.jsonl;
               config changes can be undone with `esimtm config rollback`
```

A few words used below:

- **Profile**: which tools you want. `analog` = KiCad + eSim's ngspice (with
  what it needs to build); `digital` = analog + GHDL, Verilator, Icarus, make,
  gcc; `full` = digital + eSim's Python environment.
- **Flow**: an eSim feature, for example "NGHDL (GHDL) VHDL co-simulation".
  `status` says which flows are ready and what blocks the others.
- **Manifest** (`manifests/esim-2.6.toml`): the list of tools, versions and
  packages eSim 2.6 needs. Each value cites the eSim file it comes from.

The full design is in [`docs/design.md`](docs/design.md).

## Your first 5 minutes

On Ubuntu 24.04 (or 26.04). You need `sudo` rights. If eSim is already
installed, esimtm finds it. If you only downloaded eSim (the source tree), say
where it is with `--esim-home ~/eSim`, because eSim's own installer script in
that tree builds ngspice and Icarus.

**1. Get esimtm** (Python 3.11 or newer; nothing else to install to run it):

```sh
sudo apt-get update
sudo apt-get install -y git make python3 python3-venv
git clone https://github.com/Probot-01/esim-toolchain-manager.git
cd esim-toolchain-manager
make venv                 # makes .venv with esimtm in it
. .venv/bin/activate      # now the `esimtm` command works
```

**2. Look at your machine** (read-only):

```sh
esimtm status
```

On an empty Ubuntu 24.04 it says what is missing and which eSim features
cannot work yet:

```
eSim: not found (its tools can still be checked)

TOOL           STATE    VERSION  PATH           REASON
gcc            MISSING  -        -              gcc not found (looked at: PATH (gcc))
kicad          MISSING  -        -              kicad not found (looked at: PATH (kicad-cli), PATH
                                                (kicad))
make           OK       4.3      /usr/bin/make  package make
...
8 tools: 1 OK, 7 with problems: gcc MISSING, kicad MISSING, python-pyqt6 MISSING, ...

Flows (can you run it in eSim?):
  ngspice simulation               NOT READY: ngspice-nghdl is MISSING
  KiCad schematic to netlist       NOT READY: kicad is MISSING
  ...
[exit 1]
```

**3. See what install would do** (read-only):

```sh
esimtm plan --profile analog --esim-home ~/eSim
```

```
Plan for profile 'analog' on Ubuntu 24.04
Tools in the profile: kicad, ngspice-nghdl

5 action(s), needs sudo and network:
  0. refresh package lists: sudo env DEBIAN_FRONTEND=noninteractive ... apt-get ... update
  1. install gcc [apt, sudo, network], download: 75.1 MB
  2. install kicad [apt, sudo, network], download: unknown (from ppa:kicad/kicad-9.0-releases, added first)
  ...
  5. install iverilog, ngspice-nghdl [delegate, sudo, network], download: unknown (eSim builds ngspice and Icarus from source)
     $ (in /home/esim/eSim/nghdl) ./install-nghdl.sh --install
```

**4. Install** (shows the same plan and asks `Run these 5 action(s)? [y/N]` first; takes a
few minutes, mostly KiCad and eSim's simulator build):

```sh
esimtm install --profile analog --esim-home ~/eSim
```

**5. Check that eSim's features now work**, by using each tool:

```sh
esimtm status --deep
```

```
Flows (can you run it in eSim?):
  ngspice simulation               ready
  Verilog Verifier                 ready
  d_cosim (Icarus) co-simulation   ready
  NgVeri (Verilator) models        NOT READY: python-pyqt6 is MISSING
  NGHDL (GHDL) VHDL co-simulation  ready
  KiCad schematic to netlist       ready
  eSim GUI                         NOT READY: python-pyqt6 is MISSING
```

NgVeri and the eSim window need eSim's Python environment, which is in the
`full` profile: `esimtm install --profile full --esim-home ~/eSim` adds it.

These steps were run exactly like this in fresh Ubuntu 24.04 and 26.04
containers; the complete transcripts are
[`docs/demo/fresh-clone.txt`](docs/demo/fresh-clone.txt) and
[`docs/demo/fresh-clone-26.04.txt`](docs/demo/fresh-clone-26.04.txt). Without
the venv you can also run it from the repository root as
`PYTHONPATH=src python3 -m esimtm status`.

## Common tasks

Every command and output below is real; the full outputs are in
[`docs/demo/commands/`](docs/demo/commands/), made by
[`eval/readme_examples.sh`](eval/readme_examples.sh) in fresh containers.

| I want to... | Run | Changes anything? |
|---|---|---|
| check my setup | `esimtm status` | no |
| check it properly, by using each tool | `esimtm status --deep` | no |
| know what to do about each problem | `esimtm doctor` | no |
| install everything eSim needs | `esimtm install --profile full` | yes, after asking |
| see the plan first | `esimtm plan --profile full` | no |
| fix a broken tool | `esimtm install --profile full` (the same command repairs) | yes, after asking |
| see eSim's config files and their problems | `esimtm config show` | no |
| fix eSim's config | `esimtm config apply` | yes, snapshot first |
| undo a config change | `esimtm config rollback` | yes |
| look for safe updates | `esimtm check-updates` | no |
| install those updates | `esimtm update` | yes, after asking |
| see what was done | `esimtm log` | no |
| move a stray file aside, and put it back | `esimtm install --profile full --quarantine-unowned`, `esimtm quarantine restore` | yes |

### Fix a broken tool

Here eSim lost one line of its config (`NGHDL_HOME` in `~/.nghdl/config.ini`),
so it silently uses the system ngspice, which cannot run NGHDL or d_cosim.
`esimtm status` explains it:

```
ngspice-nghdl  WRONG_VARIANT  42       /usr/bin/ngspice
               eSim would run apt's ngspice (/usr/bin/ngspice, version 42), not eSim's NGHDL build:
               no ghdl.cm and no ivlng. eSim's build is still at /home/esim/nghdl-simulator, but
               ~/.nghdl/config.ini has no [NGHDL] NGHDL_HOME, so eSim fell back to PATH. Restore
               NGHDL_HOME; no rebuild needed
...
  NGHDL (GHDL) VHDL co-simulation  NOT READY: ngspice-nghdl is WRONG_VARIANT (ghdl.cm, ivlng); config: [NGHDL] NGHDL_HOME is not set
```

`esimtm install --profile full` restores the line (backing up the file first)
and removes the system ngspice, so eSim's own build is found again:

```
[1/1] fix-path ngspice-nghdl
    | edited /home/esim/.nghdl/config.ini (backup: /home/esim/.esim-tm/backups/config.ini.20261122T134342320966Z)
    | The following packages will be REMOVED:
    |   ngspice*
...
8 tools: 8 OK.
```

Full log: [`eval/audit/integration.log`](eval/audit/integration.log).

Another example: eSim's Python environment lost one module (PyQt6.QtSvg).
The plan reinstalls just that package
([`docs/demo/commands/F13.txt`](docs/demo/commands/F13.txt)):

```
$ esimtm plan --profile full
1 action(s), needs sudo and network:
  0. refresh package lists: sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get -o DPkg::Lock::Timeout=120 update
  1. reinstall python-pyqt6 [apt, sudo, network], download: 32.1 kB
     why: eSim's venv (/home/esim/.esim/env/bin/python3) cannot import PyQt6.QtSvg:
          ModuleNotFoundError: No module named 'PyQt6.QtSvg'
```

After `esimtm install --profile full --yes` all 8 tools are OK, and running
install again prints `Nothing to install.`

### Change eSim's config, and undo it

```
$ esimtm config apply --dry-run
Changes:
  ~/.nghdl/config.ini
    [NGHDL] NGHDL_HOME = /home/esim/nghdl-simulator (new key)
      because NGHDL_HOME is not set; the build is at /home/esim/nghdl-simulator

$ esimtm config apply --yes
...
Snapshot 20261122T205358Z saved in ~/.esim-tm/snapshots/20261122T205358Z.
Wrote ~/.nghdl/config.ini.
ngspice-nghdl: WRONG_VARIANT -> SHADOWED
Tools with problems remain; `esimtm doctor` gives the next steps.
Undo with: esimtm config rollback 20261122T205358Z

$ esimtm config rollback --list
20261122T205358Z  before config apply  (~/.esim/config.ini, ~/.nghdl/config.ini)

$ esimtm config rollback --yes
Snapshot 20261122T205358Z (before config apply, 2026-11-22T20:53:58Z):
  ~/.esim/config.ini: unchanged
  ~/.nghdl/config.ini: restore
~/.nghdl/config.ini: restored
The current files were saved first as 20261122T205359Z (`esimtm config rollback 20261122T205359Z` undoes this).
```

`config apply` only edits the file. Here the system ngspice still comes first
on PATH (SHADOWED), so `install` is still needed to remove it, as above.

### See what was done

```
$ esimtm log --tail 3
2026-11-22T20:53:40Z  exit 0  esimtm check-updates
2026-11-22T20:53:50Z  exit 0  esimtm update --dry-run
2026-11-22T20:53:51Z  exit 0  esimtm --json status  all OK
```

## Command reference

General form: `esimtm [--json] [--manifest FILE] COMMAND [options]`.
`esimtm --help` and `esimtm COMMAND --help` print the same options.

| Option | Meaning |
|---|---|
| `--json` | print JSON instead of text ([`docs/json-schema.md`](docs/json-schema.md)); works with every command |
| `--manifest FILE` | use another tool list instead of `manifests/esim-2.6.toml` |
| `--version` | print the version |

### `status`: what is installed, and is it right? (read-only)

```
esimtm status [--deep] [--gui]
```

- `--deep`: also use each tool the way eSim does (about 1.5 s): simulate an
  RC circuit and compare with the exact answer, load `ghdl.cm` and `ivlng`,
  compile and link VHDL with GHDL, build a Verilog model with Verilator and
  make, run Icarus with libvvp, export a KiCad netlist, import eSim's PyQt6.
- `--gui` (with `--deep`, Linux): also open a schematic in KiCad's editor on a
  virtual screen and check eSim's symbol libraries are found. Needs
  `sudo apt install xvfb x11-utils`; skipped without them.

```
$ esimtm status --deep
eSim 2.6 (native, /home/esim/eSim)

TOOL           STATE  VERSION  PATH
gcc            OK     13.3.0   /usr/bin/gcc
               package gcc-13-x86-64-linux-gnu
kicad          OK     9.0.9    /usr/bin/kicad-cli
...
ngspice-nghdl  OK     45       ~/nghdl-simulator/install_dir/bin/ngspice
               eSim's NGHDL build ([NGHDL] NGHDL_HOME)

8 tools: 8 OK.

Flows (can you run it in eSim?):
  ngspice simulation               ready
  ...
  eSim GUI                         ready

Use-emulating checks:
CHECK       TOOL           RESULT     TIME  MESSAGE
ngspice     ngspice-nghdl  pass       0.0s  RC step response within 1%: 3.1606 V at 1 ms, 4.3233 V
                                            at 2 ms
codemodels  ngspice-nghdl  pass       0.1s  ghdl.cm loads in ngspice; ivlng.so loads
ghdl        ghdl           pass       0.2s  analysed and elaborated with -Wl,stub.o, as NGHDL links
                                            ghdlserver.o
...
[exit 0]
```

### `verify`: only the use-it checks (read-only)

```
esimtm verify [--profile analog|digital|full] [--gui]
```

```
$ esimtm verify --profile analog
CHECK       TOOL           RESULT     TIME  MESSAGE
ngspice     ngspice-nghdl  pass       0.0s  RC step response within 1%: 3.1606 V at 1 ms, 4.3233 V
                                            at 2 ms
codemodels  ngspice-nghdl  pass       0.0s  ghdl.cm loads in ngspice; ivlng.so loads
                                            (/home/esim/nghdl-simulator/install_dir/lib/ngspice)
kicad       kicad          pass       0.1s  exported a kicadxml netlist with R1

3 of 3 checks passed.
```

### `doctor`: status, next to eSim's own doctor, with next steps (read-only)

```
esimtm doctor
```

```
eSim's own doctor (src/maker/ToolchainCheck.py):
  13 checks, 0 failed.

  TOOL           ESIMTM          ESIM DOCTOR  AGREE
  gcc            OK              OK           yes
  kicad          OK              no check     -
  ...
```

### `plan`: what install would do (read-only)

```
esimtm plan --profile analog|digital|full [--esim-home TREE] [--quarantine-unowned]
```

- `--profile`: which tools (see [profiles](#how-it-works-in-plain-words)).
- `--esim-home TREE`: a downloaded eSim tree; its installer script builds
  ngspice and Icarus. Not needed when eSim is installed.
- `--quarantine-unowned`: see `install`.

### `install`: install or repair (changes the system, after asking)

```
esimtm install --profile analog|digital|full [--esim-home TREE] [--yes] [--dry-run]
               [--allow-root] [--quarantine-unowned]
```

- Prints the plan and asks `Run these N action(s)? [y/N]`. `--yes` skips the question (for
  scripts); `--dry-run` prints the plan and stops.
- Runs as your user and calls `sudo` for apt; it refuses to run as root
  unless `--allow-root`.
- Repairs too: a broken or wrong tool gets the step that fixes it (reinstall,
  switch GHDL's kind, rebuild eSim's ngspice, fix a config path).
- A file no package owns (a stray `/usr/local/bin/ghdl`) is never deleted; it
  is listed under "Needs you". With `--quarantine-unowned` it is moved to
  `~/.esim-tm/quarantine/` instead, so the packaged tool behind it is used:

```
$ esimtm install --profile full --yes --quarantine-unowned
1 action(s), needs sudo:
  1. quarantine ghdl [quarantine, sudo]
     why: /usr/local/bin/ghdl belongs to no package and runs before /usr/bin/ghdl (package
          ghdl-common): WRONG_VARIANT, /usr/local/bin/ghdl uses the mcode backend; NGHDL needs
          llvm or gcc (`ghdl -e -Wl,...` fails with mcode)
     $ sudo mv -- /usr/local/bin/ghdl '/home/esim/.esim-tm/quarantine/<time>/'

[1/1] quarantine ghdl
    | moved /usr/local/bin/ghdl to /home/esim/.esim-tm/quarantine/20261122T205417942595Z/ghdl (restore: esimtm quarantine restore 20261122T205417942595Z)
...
8 tools: 8 OK.
```

If a step fails or you press Ctrl-C, the config edits of this run are rolled
back (exit 3). Running install again when all is well prints
`Nothing to install.`

### `quarantine`: list or put back moved files

```
esimtm quarantine list
esimtm quarantine restore [ID] [--yes]       # default: the newest
```

```
$ esimtm quarantine list
20261122T205417942595Z  /usr/local/bin/ghdl  (ghdl, mode 755, 6200544 bytes)
    why: /usr/local/bin/ghdl belongs to no package and runs before /usr/bin/ghdl ...

$ esimtm quarantine restore --yes
restored /usr/local/bin/ghdl (mode 755, uid 0:0)
```

### `config`: eSim's config files

```
esimtm config show                                         # read-only
esimtm config apply [--set SECTION.KEY=VALUE] [--dry-run] [--yes]
esimtm config rollback [ID] [--list] [--yes]               # default: the newest snapshot
```

- `show`: both files (`~/.esim/config.ini`, `~/.nghdl/config.ini`), every
  value as eSim reads it, the problems found, and the path eSim will use for
  each tool.
- `apply`: repairs `~/.nghdl/config.ini` (for example a missing
  `NGHDL_HOME`); `--set COSIM.VVP=/opt/iv/bin/vvp` sets a key yourself. A
  snapshot is saved first.
- `rollback`: puts a snapshot back, byte for byte (and snapshots the current
  files first, so a rollback can be undone too).

Example output: [Change eSim's config, and undo it](#change-esims-config-and-undo-it).

### `check-updates` and `update`: newer versions, within what eSim 2.6 was tested with

```
esimtm check-updates [--refresh]                            # read-only
esimtm update [--refresh] [--dry-run] [--yes] [--allow-untested]
```

- `--refresh` runs `sudo apt-get update` first.
- `update` never goes past the newest version tested with eSim 2.6 (the
  TESTED MAX column) unless you add `--allow-untested`.

```
$ esimtm check-updates
TOOL           STATUS       INSTALLED  UPDATE TO  NEWEST  TESTED MAX
kicad          up-to-date   9.0.9      -          -       9.x
verilator      up-to-date   5.020      -          -       5.032
ghdl           up-to-date   4.1.0      -          -       5.0.1
iverilog       not-managed  14.0       -          -       14.0
               built from source by eSim's nghdl/install-nghdl.sh; a newer one comes
               with a newer eSim (rerun `esimtm install` from that tree)
...
8 tools: 6 up-to-date, 2 not-managed.
```

### `log`: what esimtm did

```
esimtm log [--tail N]          # default: the last 10
```

Every command and every install step is in `~/.esim-tm/actions.jsonl`;
`esimtm --json log` prints the entries as JSON.

### JSON output

Any command with `--json` prints one JSON document (keys described in
[`docs/json-schema.md`](docs/json-schema.md)), for scripts and CI:

```
$ esimtm --json status | head -n 12
{
  "command": "status",
  "config_problems": [],
  "esim": {
    "config_home": "/home/esim/eSim",
    "home": "/home/esim/eSim",
    ...
```

### Exit codes

| Code | Meaning |
|---|---|
| 0 | all OK (TOO_NEW is only a warning), done, or nothing to do |
| 1 | problems found (a tool, or a config problem that blocks a flow), updates available, or a tool still not healthy afterwards |
| 2 | usage error or invalid manifest |
| 3 | a change failed or was interrupted; this run's config edits were rolled back |
| 4 | refused (unsupported platform, root without `--allow-root`, no terminal without `--yes`, declined) |

### Files and environment

| What | Where |
|---|---|
| action log (JSON Lines, every command and install step) | `~/.esim-tm/actions.jsonl` |
| eSim installer output | `~/.esim-tm/logs/` |
| config snapshots (`config rollback`) | `~/.esim-tm/snapshots/` |
| quarantined files (`quarantine restore`) | `~/.esim-tm/quarantine/` |
| `ESIMTM_HOME` | moves all of the above |
| `NO_COLOR` | turns colour off (colour is used only on a terminal) |
| `COLUMNS` | output width; under 80 columns the table becomes a list |

esimtm reads eSim's `~/.esim/config.ini` and `~/.nghdl/config.ini`. It
repairs the second, and writes the first only when it is missing or has no
`eSim_HOME`, always after a snapshot. It never deletes a file that no package
owns. It reads no other configuration and stores no secrets.

## Requirements

- Ubuntu 24.04 (main target) or 26.04, x86_64, or Windows 10/11 x64
  (see [Windows](#windows)). Ubuntu 23.04 and 25.04 are detect-only. Other
  Linux systems, macOS and non-x86_64 machines get read-only checks, and
  install is refused there with a reason.
- Python 3.11 or newer (24.04 has 3.12). esimtm uses only Python's standard
  library; `make venv` also installs the test tools (`pytest`, `ruff`).
- `sudo` rights for `install`, `update` and some repairs; esimtm asks first.
- An eSim 2.6 tree to build ngspice and Icarus (they come from eSim's own
  installer script): found automatically if eSim is installed, otherwise
  `--esim-home ~/eSim`.

## Windows

eSim 2.6 on Windows is a single bundled installer: one tree, by default
`C:\FOSSEE\eSim`, holding its own Python, its custom ngspice, the official
ngspice, KiCad 9, Icarus and, as an optional "HDL toolchain" component, MSYS2
with gcc, make, Verilator and GHDL. Every piece is pinned by URL and SHA-256 in
eSim's `windows/deps-manifest.json`. esimtm works with that layout, which is
described with citations in [`docs/windows-notes.md`](docs/windows-notes.md):

- `status`, `doctor` and `verify` find each tool where eSim's launcher and
  `CosimConfig` look. Flows that the install cannot run by its own design
  are reported as not available, not as broken: d_cosim and NGHDL with the
  official ngspice, d_cosim with an Icarus that has no libvvp, and NgVeri and
  NGHDL without the HDL component.
- `install` stages a missing or damaged piece from eSim's own pins. It
  downloads over HTTPS, verifies the SHA-256 (and refuses a mismatch),
  extracts the file as eSim's build script does, and swaps it in only once
  the expected executable is there. It does not compile eSim's custom ngspice
  or the libvvp Icarus, and it does not install MSYS2: those come from eSim's
  own installer. Writing under `C:\FOSSEE` needs an administrator prompt;
  without one, install refuses with exit 4.
- `config` shows eSim's two config files and manages the user-level
  `ESIM_*` overrides in `HKCU\Environment`, with a snapshot and `rollback`.
  eSim rewrites the config files itself at every launch.
- `check-updates` compares each tool with the version eSim 2.6 pins.

In PowerShell (Python 3.11+ from python.org; Git and 7-Zip for `install`):

```powershell
git clone https://github.com/Probot-01/esim-toolchain-manager.git
cd esim-toolchain-manager
py -3.12 -m pip install --user -e .          # puts `esimtm` on your user PATH
esimtm status                                 # an installed eSim (C:\FOSSEE\eSim) is found by itself
$env:ESIM_HOME = "C:\path\to\eSim"            # or point every command at a downloaded eSim 2.6 tree
esimtm status
esimtm install --profile analog --esim-home C:\path\to\eSim   # in an administrator PowerShell
esimtm verify --profile analog
esimtm config show
esimtm check-updates
```

The commands and options are the same as on Ubuntu, with these differences:

| | Ubuntu | Windows |
|---|---|---|
| where tools come from | apt, and eSim's `install-nghdl.sh` for ngspice and Icarus | eSim's pinned downloads (`deps-manifest.json`), SHA-256 checked |
| what `install` needs | `sudo` (it asks) | an administrator PowerShell to write under `C:\FOSSEE` (else exit 4), 7-Zip |
| what `config apply/rollback` changes | `~/.nghdl/config.ini` | user `ESIM_*` variables in `HKCU\Environment` |
| `update` | installs newer apt versions within the tested maximum | not available yet; `check-updates` compares with eSim's pins |
| `--gui`, `--quarantine-unowned` | yes | not applicable |

Real output from a Windows 11 machine without eSim:
[`docs/demo/windows-host.txt`](docs/demo/windows-host.txt).

Tested where: the read-only commands ran on a real Windows 11 host with no
eSim installed ([`docs/demo/windows-host.txt`](docs/demo/windows-host.txt)).
Windows behaviour is unit-tested on fake Windows machines
(`tests/test_windows.py`, on every OS). A real install from nothing runs only
on throwaway GitHub Actions `windows-latest` runners (`.github/workflows/ci.yml`):
`install --profile analog` downloads, verifies and stages eSim's pinned KiCad
and ngspice, then `status --deep`, `verify`, a second no-op install and a
registry `config apply`/`rollback` run. See
[`docs/verification.md`](docs/verification.md) for what that covers.

**CI status:** green on every job (first at 6f5bd2b, and at a94ea32 on
`final`): Ubuntu on Python 3.11-3.14, Windows unit tests on 3.11 and 3.12, and
the real Windows install (`windows-integration`), as reported by the
repository owner from the Actions tab. The repository is private, so there is
no badge.

## Features

- **Check** (`status`): one state per tool, with the reason and the evidence
  (path, version, owning package, every other copy on PATH). The states are
  OK, MISSING, OUTDATED, TOO_NEW, WRONG_VARIANT, SHADOWED, BROKEN and
  UNKNOWN_VERSION.
- **Per-flow readiness**: can you run ngspice simulation, the Verilog
  Verifier, d_cosim, NgVeri, NGHDL, KiCad netlisting and the eSim GUI? Each
  answer comes with the tool or config key in the way.
- **Use each tool as eSim does** (`status --deep`, `verify`): an ngspice
  simulation checked against the exact answer, `ghdl.cm` and `ivlng` loaded
  in ngspice, the NGHDL `-Wl,` link, a Verilator build, an Icarus run with
  libvvp, a KiCad netlist export, the GUI imports. About 1.5 s in total.
  Optionally (`--gui`), open a schematic in KiCad's editor under Xvfb and
  check eSim's symbol libraries resolve.
- **Compare with eSim's own doctor** (`doctor`), side by side, with a next
  step for every problem.
- **Install or repair** a profile (`analog`, `digital`, `full`) from a
  dependency-ordered plan that is shown first. It uses apt and eSim's own
  `install-nghdl.sh`; Ctrl-C or a failed step rolls back this run's config
  edits. An unowned file shadowing a tool is never deleted; on request
  (`--quarantine-unowned`) it is moved aside, and `quarantine restore` puts
  it back.
- **Configure** eSim's paths: show both config files and the paths eSim will
  resolve, repair `~/.nghdl/config.ini`, and roll back any change from a
  snapshot.
- **Update** within the newest versions tested with eSim 2.6 only.
- **Log** every command and install step to a JSON Lines file. `--json`
  output with a schema ([`docs/json-schema.md`](docs/json-schema.md)) and
  stable exit codes.
- **Python standard library only**: nothing to `pip install` to run it
  (Ubuntu 24.04 blocks system `pip install`, PEP 668).

## Inside: the modules

```
manifest (manifests/esim-2.6.toml)   what eSim 2.6 needs, each value citing eSim's code
        |
esim_locator ── probes ── doctor_adapter      look: find eSim, run the probes, read eSim's doctor
        \        |        /
          classifier  ── flows                judge: one state per tool, then per eSim flow
              |                               (config.ini problems block flows too)
   status / doctor / verify (use-emulating checks)
              |
   planner ── executors (apt, eSim's installer, config edits) ── action log
```

- Every command goes through `runner.py`, the only place a subprocess is
  started (a test enforces this). Tests replay recorded output through the
  same interface.
- The manifest is data: tools, version ranges, the tested maximum, packages
  per Ubuntu release, profiles and flows. Each value cites the eSim file and
  line it comes from.
- Nothing is cached: every command looks at the machine again.

The full design, with the evaluation, is in [`docs/design.md`](docs/design.md),
and the decisions with their reasons are in [`docs/decisions.md`](docs/decisions.md).

## Tech stack

Python 3.11+ (standard library only at run time; `pytest`, `pytest-cov` and
`ruff` for development), Docker for the reference images and every system
test, Bash for the oracle and fault scripts.

## Verified results

Every number below comes from code in `eval/` and the result files it writes;
[`docs/verification.md`](docs/verification.md) lists each requirement with
the command that checks it and the result. Counts are given, not percentages.

**Detection on the development set** (`eval/results/dev.md`). 17 cases: 12
real eSim failure modes that break at least one flow, and 5 that break none
(the healthy machine, a harmless extra ngspice, KiCad 10, a stale
`eSim_HOME`, an old library-table row). Every checker ran 3 times on every
case, each run in a fresh container, scored against the oracle. No case gave
different results across runs.

| Checker | Caught (of 12) | Vague | Missed | False alarms (of 5) |
|---|---|---|---|---|
| B0 naive: `which` + `--version` + minimum | 4 of 12 | 1 | 7 | 5 of 5 |
| B1 the 2025 eSim Tool Manager's rules | 1 of 12 | 0 | 11 | 0 of 5 |
| B2 eSim's own `esim --doctor` | 5 of 12 | 1 | 6 | 0 of 5 |
| **esimtm `status --deep`** | **12 of 12** | **0** | **0** | **0 of 5** |
| esimtm `status` (no use-emulating checks) | 12 of 12 | 0 | 0 | 0 of 5 |

*Caught* means the culprit tool was flagged with the right cause; *vague*
means something else was flagged. Ablations: without the doctor-gap rules
11 of 12; without the gap rules and the checks
5 of 12; without provenance 11 of 12; with eSim's
doctor fed in 12 of 12. This table is identical before and after the
final fixes.

**Per-flow readiness vs the oracle** (17 cases x 3 runs x 6 flows). esimtm
reports each flow as ready or not itself; the baselines report tools, so a
flow counts as predicted broken for them when a tool it needs is flagged.

| | broken, predicted broken | broken, predicted ready | ready, predicted broken | ready, predicted ready |
|---|---|---|---|---|
| esimtm, readiness per tool (before) | 51 | 0 | 24 | 231 |
| **esimtm, readiness per component (now)** | **51** | **0** | **0** | **255** |
| eSim's doctor | 30 | 21 | 9 | 246 |

On the held-out faults (one run each, every flow the oracle judged): before
the final fixes, 5 broken flows predicted, 2 missed and 1 false alarm; now 7,
0 and 0. The final fixes were made after these faults were seen, so the "now"
numbers are not held-out measurements.

**Held-out faults** (6 faults built from public eSim bug reports after the
checks were frozen; 4 can be scored). At the held-out run esimtm caught
3 of 4, with 0 of 1 false alarms, and eSim's doctor 3 of 4; the miss was HO5,
`hdlparse` missing from eSim's venv. The venv check was then extended to
catch it (`docs/check-changes.md`): esimtm now catches 4 of 4. That second number
is not a held-out measurement, because the fix was made after seeing HO5.

**Generated config faults** (`eval/results/mutations.md`, plan H4).
33 mutations of `~/.nghdl/config.ini`, generated mechanically from the
real file (delete, misspell or re-point each key; delete or misspell each
section; empty, missing or unparseable file).

| | breaking | harmless | esimtm detected | of which names the config | false alarms | eSim's doctor |
|---|---|---|---|---|---|---|
| first run | 27 | 6 | 9 | 0 | 0 | 16 |
| after the config fix | 27 | 6 | 26 | 20 | 0 | 16 |
| now | 26 | 7 | 26 | 20 | 0 | 16 |

The fixes were prompted by this set, so the later rows are not unbiased. The
last change is in the oracle, not in esimtm. The one remaining "miss", a
`[COSIM] IVERILOG_LIB` pointing nowhere, does not break d_cosim:
eSim skips such a value (`CosimConfig.iverilog_libdir()`, CC:319-338), and
eSim's own `test_dcosim_simulation.py` gives the same 7 passes with and
without it. The oracle had used the value as written; it now resolves it as
eSim does.

**Repair.** `install --profile full --yes` repaired 10 of the 12
flow-breaking faults (the oracle passes every flow afterwards). The other
two, F2 and F6, are left as manual steps by default: the culprit is a file no
package owns, which esimtm never deletes. With `--quarantine-unowned` it moves
that file aside and repairs them too, 12 of 12; after `quarantine restore` the
fault is back (its own closing checks pass and `status --deep` reports the tool
BROKEN again). Every second install planned nothing.

**From nothing.** The `full` profile, next to a downloaded eSim 2.6 tree, in
an empty container: Ubuntu 24.04 install exit 0 in 5 min 24 s, all 8 OK; 26.04 exit 0
in 5 min 47 s, all 8 OK; each rerun nothing to do. `install` wrote `~/.esim/config.ini` itself.
Afterwards, on both releases, eSim's own doctor exits 0, the oracle's
simulation, NGHDL, d_cosim and KiCad flows pass, and eSim's NgVeri pipeline,
run on the tree, exits 0. The oracle's NgVeri and GUI flows are not judged
there, because they find eSim only through the launcher eSim's own installer
creates.

**Everything else.** 28 of 28 failure-mode scenarios of the real CLI
pass (`eval/audit/functional.md`): bad and missing manifests, a dependency
cycle, an unwritable log directory, a corrupt log, corrupt and missing
config files, no terminal, root, a held dpkg lock, no network, Ctrl-C during
install, low disk space for eSim's build, and `--json` for every command.
`make test` (551 tests) and `make test-docker` (18) pass, with 92% branch
coverage. Gate 3 matched 88 of 88 written-down tool states; Gate 7 verdicts are
unchanged by every logged check change
(`docs/check-changes.md`). The version comparison agrees with real
`dpkg --compare-versions` on 5000 + 5000 random pairs. On a healthy machine
the median of 5 runs was 0.83 s for `status` and 1.63 s for
`status --deep`.

## Limitations

- **F2 and F6 are manual unless asked.** esimtm never deletes a file that no
  package owns. A stray `/usr/local/bin/ghdl` or Verilator 4 is reported
  with the exact path to remove; `--quarantine-unowned` moves it aside
  instead, reversibly.
- **Ubuntu 24.04 is the main target.** 26.04 is installed and tested from an
  empty image. 23.04 and 25.04 are detect-only, and other Linux systems are
  read-only, as is macOS. Install is refused on non-x86_64 (a unit test only:
  no such machine was available).
- **Windows: esimtm does not build eSim's custom pieces.** It stages eSim's
  pinned files (the official ngspice, KiCad, Bleyer's Icarus, Python), so
  d_cosim and NGHDL stay unavailable unless eSim's own installer provided its
  custom ngspice and the libvvp Icarus. The HDL toolchain (MSYS2) is left to
  eSim's installer. The Verilator check is not run on Windows. A real Windows
  install was tested only on GitHub Actions runners, and the read-only
  commands on one Windows 11 host.
- **The KiCad editor is checked only on request** (`--gui`), and only for
  opening a schematic and finding eSim's library files: KiCad's own dialogs
  cannot be read, so libraries KiCad fails to parse are not reported. On a
  healthy eSim 2.6 install KiCad 9 already fails to parse some of eSim's
  legacy `.lib` libraries (`eval/results/kicad-gui.md`).
- **The checks are small**: each tool is used on a tiny input.
- **Rollback covers config edits, not apt**: installed packages stay
  installed after a failure, as with apt itself.
- **Same-author evaluation**: the faults, the held-out set, the mutation
  operators and the tool share an author. The final fixes were prompted by
  the held-out and mutation results, so the numbers after them are not
  unbiased measurements; the earlier results are kept next to them. Some
  faults are emulated (F6's Verilator 4 is a shim), and the held-out faults
  are reconstructions of their reports.
- **The oracle runs once per fresh container** (a second NgVeri build blocks
  on an eSim dialog), and it reaches NgVeri and the GUI only through eSim's
  launcher.

## Development

```sh
make test          # unit tests (no Docker, no network)
make lint          # ruff, the same command as CI
make ci            # the ubuntu CI job: pytest -q, then ruff
make ci-clean      # the same job in clean python:3.11 and 3.12 containers (Docker)
make cov           # branch coverage, htmlcov/
make pdf           # docs/design.pdf, the design document as a formal PDF (Docker)
```

The system tests need Docker and the reference images, built with
`docker/build.sh` (see [`docker/README.md`](docker/README.md)), plus an eSim
checkout at the pinned commit for the evaluation ([`eval/README.md`](eval/README.md)):

```sh
make test-docker                 # tests that run the real code in containers
make gate3                       # real probes in 4 images and 7 faults vs a written-down table
make gate7                       # the use-emulating checks on every development fault
make demo                        # real CLI output into docs/demo/
eval/run_eval.sh                 # detection: every checker x every fault x 3 runs, and repairs
bash eval/kicad_gui_real.sh      # the optional kicad-gui check on H0, F7, F14
python3 eval/eval_heldout.py     # the held-out faults
python3 eval/mutations.py run    # the config.ini mutation set
python3 eval/install_matrix.py   # installs from nothing and repairs
python3 eval/audit/functional.py # failure modes of the real CLI
bash eval/audit/integration.sh   # every command in one session, judged by the oracle
```

`bash eval/readme_examples.sh` reruns every Ubuntu example in this README in
fresh containers and rewrites `docs/demo/commands/`.

Walkthroughs of each part, written while building it, are in
[`dev-notes/guides/`](dev-notes/guides/) (development notes, not part of the
submitted documentation).

## Repository layout

| Path | What |
|---|---|
| `src/esimtm/` | the tool (`cli.py` is the entry point) |
| `manifests/esim-2.6.toml` | what eSim 2.6 needs, each value citing eSim's code |
| `tests/` | unit tests, golden outputs, recorded-machine helpers |
| `fixtures/` | command output recorded in the reference images |
| `docker/` | the reference images (empty 24.04 and 26.04, analog-only, full eSim 2.6) |
| `eval/` | the oracle (eSim's real flows), faults, baselines, gates, results, audit |
| `docs/` | the documentation: design, verification, decisions, doctor gaps, Windows notes, JSON schema, real demo output ([index](docs/README.md)) |
| `dev-notes/` | development notes: walkthroughs and the video script (not part of the submission's documentation) |
| `tools/` | fixture capture and a JSON observer |

## Future work

- Report the eSim doctor gaps upstream (`docs/doctor-gaps.md`), starting with G1:
  a one-line fix that makes the doctor see an mcode GHDL.
- A held-out set written by someone who has not seen esimtm.
- Parse KiCad symbol libraries in the `--gui` check (today it finds the files,
  but cannot see KiCad's parse errors).

## Credits

- [eSim](https://esim.fossee.in/) by FOSSEE, IIT Bombay. Every requirement in
  the manifest, and every flow the oracle runs, comes from eSim's own source
  at the pinned commit `d86c189`. eSim's own installers do the builds.
- The method follows ConfErr (Keller, Upadhyaya and Candea, DSN 2008) for
  generated configuration faults and PCheck (Xu et al., OSDI 2016) for
  checks that use a component the way the application does.
- Baseline B1 re-implements the detection rules of the 2025 eSim Tool
  Manager (`github.com/Autumn-21/eSim-Tool-Manager`), with each rule cited.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
