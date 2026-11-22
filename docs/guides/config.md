# Walkthrough: how `esimtm config` works

## The idea in one paragraph

eSim finds most of its tools through two small ini files in your home
directory. When a line in one of them goes missing or points to the wrong
place, eSim quietly falls back to whatever is on PATH, and a flow breaks with
no clear message. `esimtm config show` prints both files, says what is wrong
with them, and shows which binary eSim will really run for each tool.
`config apply` repairs `~/.nghdl/config.ini` so it says what eSim's installer
would have written. Before any write it saves a snapshot of both files, and
`config rollback` puts them back byte for byte. Code: `src/esimtm/config.py`.
Tests: `tests/test_config.py`.

## The two files

| File | Written by | Keys | Read by |
|---|---|---|---|
| `~/.esim/config.ini` | install-eSim.sh `createConfigFile` (IE:755-768) | `[eSim] eSim_HOME`, and `LICENSE`, `KicadLib`, `IMAGES`, `VERSION`, `MODELICA_MAP_JSON` written as `%(eSim_HOME)s/...` | `Appconfig.load_config` (`MODELICA_MAP_JSON`); eSim's maker `Appconfig` (`eSim_HOME`, which NgVeri needs: src/maker/Appconfig.py:26-28) |
| `~/.nghdl/config.ini` | install-nghdl.sh `createConfigFile` (IN:432-459) | `[NGHDL] NGHDL_HOME`, `DIGITAL_MODEL`, `RELEASE`; `[SRC] SRC_HOME`, `LICENSE`; `[COSIM] IVERILOG`, `VVP`, `IVERILOG_LIB` (only when the libvvp build worked) | `CosimConfig` (ngspice, iverilog, vvp, libvvp), NGHDL, the doctor |

Two facts shape everything below:

- eSim runs from the tree its launcher names, not from `eSim_HOME` (see the
  locator walkthrough and eval F9). So a *wrong* `eSim_HOME` breaks no flow.
  A *missing* one does: eSim's maker sets `Appconfig.lib_loc` only when the
  key exists (src/maker/Appconfig.py:26-28), and NgVeri's KiCad symbol step
  then stops with AttributeError (createkicad.py:46). esimtm reports a
  missing file or key as a problem that blocks NgVeri, and both `config
  apply` and `install` write the file as install-eSim.sh does (IE:760-766),
  when the eSim tree is known (the launcher's, the locator's, or the one
  install-nghdl.sh recorded as `[SRC] SRC_HOME`).
- `CosimConfig` skips a config value that names a missing file, without a
  word, and moves on to the bundled copy and then PATH (CC:247-260). That is
  why a broken `~/.nghdl/config.ini` shows up as "the wrong ngspice" or "no
  d_cosim", never as an error.

## `config show`

1. **Read each file the way eSim does.** `read_config` uses a plain
   `ConfigParser()`, exactly like `CosimConfig._cfg_get`, so a file that eSim
   cannot parse (no section header, a key twice) is reported as
   `UNPARSEABLE`, and every value is shown twice: as written and as eSim
   reads it (`DIGITAL_MODEL = %(NGHDL_HOME)s/src/xspice/icm  ->
   /home/esim/nghdl-simulator/src/xspice/icm`). A second parser is used only
   to show key names with their original case.
2. **Check them** (`check`). Each finding is a `problem` (a flow breaks, or
   esimtm could not write the file) or a `note`:

   | Code | File | Level | Meaning |
   |---|---|---|---|
   | `MISSING` | nghdl | problem | no file: eSim runs the first ngspice on PATH |
   | `MISSING` | esim | note | eSim 2.6 starts anyway; only the Modelica map is lost |
   | `UNPARSEABLE` | either | problem | eSim reads nothing from it |
   | `NGHDL_HOME_MISSING` | nghdl | problem | eval F8: eSim falls back to PATH's ngspice |
   | `NGHDL_HOME_STALE` | nghdl | problem | it names a folder with no `install_dir/bin/ngspice` |
   | `INTERPOLATION` | either | problem | a `%(...)s` reference cannot be filled in |
   | `COSIM_STALE` | nghdl | note | a `[COSIM]` path is gone; eSim skips it silently |
   | `COSIM_NO_LIBVVP` | nghdl | problem | eval F5: eSim's iverilog has no libvvp, but eSim's own Icarus build is there |
   | `ESIM_HOME_STALE`, `HOME_MISMATCH` | esim | note | from the locator; eval F9 |
   | `PATH_MISSING` | esim | note | a derived key names a path that does not exist |
   | `NOT_WRITABLE` | either | problem | the file or its folder is not yours (an old `sudo` run) |

   Each finding that esimtm can fix says how: `esimtm config apply`, a
   `--set` line, or the exact `sudo chown -R "$USER": ~/.nghdl`.
3. **The paths eSim will use.** This is not new code: it is the same probe
   snapshot as `status`, which already follows eSim's lookup order (env var,
   then config, then bundled, then PATH). `show` prints each tool's binary
   and where it came from, and for Icarus also `vvp`, the libvvp folder, and
   whether d_cosim can work.

Exit code: 1 if there is any problem, else 0.

## `config apply`, traced on eval F8

F8 deleted the `NGHDL_HOME` line and put apt's ngspice 42 on
`/usr/bin/ngspice`. Test: `test_apply_repairs_f8_with_a_snapshot_and_keeps_the_rest`.

1. **Refusals first.** As root without `--allow-root`, or with no terminal
   and no `--yes`, it stops with exit 4. Writing these files as root is what
   makes them root-owned in the first place.
2. **Plan the changes** (`plan_changes`). Three rules, and only for things
   that are on disk:
   - `NGHDL_HOME`: if it is missing or names no build, and a build is found
     (at the configured place or install-nghdl.sh's default
     `~/nghdl-simulator`), set it. Here: `NGHDL_HOME =
     /home/esim/nghdl-simulator (new key)`.
   - `DIGITAL_MODEL` and `RELEASE`: if missing, add them as the installer
     writes them, `%(NGHDL_HOME)s/...`, when that folder exists.
   - `[COSIM]`: if eSim's own Icarus build (`<NGHDL_HOME>/iverilog`, with
     libvvp) exists, and either the iverilog eSim resolves has no libvvp or a
     key names a missing file, point all three keys at that build (F5).

   `--set SECTION.KEY=VALUE` adds your own changes first. Only the keys in
   `KNOWN_KEYS` are accepted (a typo is a usage error, exit 2), and the value
   must be a real file, folder or eSim tree. `apply` touches
   `~/.esim/config.ini` only to write a missing file or `eSim_HOME`, or for
   `--set eSim.eSim_HOME=TREE`.
3. **Show them** with the reason for each. `--dry-run` stops here.
4. **Can we write?** `write_problem` checks that the file is yours and
   writable and that its folder is too (an atomic replace needs both). If
   not, it prints the `chown` that fixes it and exits 4. It never runs sudo.
5. **Snapshot** (`save_snapshot`), described below.
6. **Write.** Each file is edited line by line with the same
   `set_ini_key` the installer uses, so comments, key order and the
   `%(NGHDL_HOME)s` interpolations stay exactly as they were. Then
   `atomic_write_bytes` writes a temporary file in the same folder, flushes
   it to disk, and renames it over the old one. The file keeps its mode; a
   new file gets the mode `open()` would give it (mkstemp alone would make
   it 0600).
7. **Look again.** The tools are probed again. If a tool that was healthy
   before is not healthy now, the snapshot is restored and the exit code is 3.
   If a write fails halfway through two files, the same happens.
8. **Report.** For F8: `ngspice-nghdl: WRONG_VARIANT -> SHADOWED`. eSim now
   runs its own build; apt's ngspice still sits first on PATH, which only
   `esimtm install` fixes (it purges the package, as eSim's installer does).
   The last line is the undo command: `esimtm config rollback <id>`.

Everything is logged to the action log (`command: "config apply"`, the
changes, the snapshot id, the exit code).

## Snapshots and `config rollback`

A snapshot is a folder `~/.esim-tm/snapshots/<UTC timestamp>/` (or under
`$ESIMTM_HOME`):

```
20261121T233500Z/
  snapshot.json       id, created, reason, and per file: path, existed, sha256, mode
  esim.config.ini     the exact bytes of ~/.esim/config.ini
  nghdl.config.ini    the exact bytes of ~/.nghdl/config.ini
```

- It is built in a hidden `.partial-...` folder and renamed into place, so a
  crash never leaves half a snapshot that rollback would trust.
- Two snapshots in the same second get `-2`, `-3`.
- Only the newest 10 are kept (`prune`).
- A file that did not exist is recorded as `existed: false`; rolling back
  removes it.

`config rollback [ID]` (newest by default):

1. checks the snapshot: every stored copy must match its SHA-256, or nothing
   is restored (exit 1);
2. lists per file "restore", "remove" or "unchanged", and asks;
3. saves the current files as a new snapshot ("before rollback to ID"), so a
   rollback can itself be undone with `config rollback <that id>`;
4. restores each file with the same atomic write and its saved mode;
5. reads them back and reports `identical: true` per file in `--json`.

`config rollback --list` shows the snapshots, newest first.

## How the tests reach a real disk

The probes look at a described machine (a `FakeFS` built from real
captures), but writes need real files. `hostfs.OverlayFS` mounts the two
config file paths of the described machine onto files in pytest's
`tmp_path`: reads and writes of those two paths go to disk, everything else
comes from the capture. `HostFS.real_path` is the identity and
`FakeFS.real_path` is None, so a test that forgets the overlay cannot write
outside `tmp_path`: `config apply` refuses with "this machine is only
described".

The two checks the plan asked for:

- **Byte-identical restore.** `test_write_then_rollback_restores_byte_identical_files`
  writes a file with CRLF line ends, a trailing space, no final newline, a
  comment and UTF-8, and mode 0640; after apply and rollback the bytes and
  the mode are the same.
- **Crash mid-write.** `test_a_crash_mid_write_leaves_the_old_file_intact`
  runs `atomic_write_bytes` in a child process that dies with `os._exit`
  just before the rename (a real crash: no exception handler runs). The old
  file is unchanged; the only trace is the unused `.config.ini.*` temporary
  file.

On a real machine: `eval/config_real.py` applies eval F8 in a fresh
full-24.04 container and runs show, apply, rollback (checked with `cmp`),
then makes the file root-owned and tries apply as the user and as root.
Its output is `docs/demo/config-F8.txt`.

## Limits

- `apply` does not lock the file. If eSim's GUI saves a manually located
  Icarus (`CosimConfig.set_manual_paths`) at the same moment, the later
  write wins. Both writes are whole-file replaces, so the file is never
  mixed.
- eSim's own `set_manual_paths` rewrites the file with ConfigParser, which
  drops comments. esimtm's snapshot taken before an `apply` keeps them.
- A stray `.config.ini.*` temporary file left by a crash is not cleaned up
  automatically; it is harmless and safe to delete.
