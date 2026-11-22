# esimtm JSON output, schema version 1

`esimtm --json status` and `esimtm --json doctor` print one JSON object.
`esimtm --json log` prints the log entries. Keys are sorted. A change that
removes or renames a key, or changes a key's meaning, raises
`schema_version`. Adding a key does not.

Examples: `tests/golden/*.json` (generated from the captured fixtures and
checked by `tests/test_cli.py`).

## `status` and `doctor`

| Key | Type | Meaning |
|---|---|---|
| `schema_version` | int | `1` |
| `esimtm_version` | string | e.g. `"0.1.0"` |
| `command` | string | `"status"` or `"doctor"` |
| `manifest.path` | string | the `--manifest` given, or the default manifest's file name |
| `manifest.esim_version` | string | the eSim version the manifest describes, e.g. `"2.6"` |
| `platform.os_id`, `platform.version_id`, `platform.pretty_name` | string or null | from os-release |
| `platform.support` | string | `"install"`, `"detect-only"` or `"unsupported-platform"` |
| `platform.wsl` | bool | running under WSL |
| `platform.arch` | string | e.g. `"x86_64"` |
| `esim.status` | string | `"found"`, `"no-esim"` or `"esim-home-stale"` |
| `esim.kind` | string or null | `"native"`, `"flatpak"`, `"snap"`, `"appimage"` |
| `esim.home` | string or null | the eSim tree in use (native) or the package location |
| `esim.version` | string or null | from `<tree>/VERSION` |
| `esim.config_home` | string or null | `eSim_HOME` in `~/.esim/config.ini` |
| `esim.launcher_home` | string or null | the tree `/usr/bin/esim` runs |
| `esim.issues[]` | list of objects | `{issue, message, path}`; `issue` is `ESIM_HOME_STALE`, `HOME_MISMATCH`, `LAUNCHER_TARGET_MISSING`, `VERSION_UNREADABLE` or `VERSION_MISMATCH` |
| `tools[]` | list of objects | one per manifest tool, in install order (below) |
| `summary.total`, `summary.healthy` | int | tool counts (`healthy` = OK or TOO_NEW) |
| `summary.problems` | list of strings | tools that are not healthy |
| `notes` | list of strings | e.g. that `--deep` is not available yet |
| `exit_code` | int | the process exit code (0 all OK, 1 problems) |

Each `tools[]` entry:

| Key | Type | Meaning |
|---|---|---|
| `tool` | string | manifest name, e.g. `"ngspice-nghdl"` |
| `state` | string | `BROKEN`, `WRONG_VARIANT`, `SHADOWED`, `MISSING`, `UNKNOWN_VERSION`, `OUTDATED`, `TOO_NEW` or `OK` |
| `healthy` | bool | `state` is OK or TOO_NEW |
| `reason` | string | why, in plain words |
| `version` | string or null | the version read from the tool |
| `path` | string or null | the binary eSim would run |
| `realpath` | string or null | `path` with symlinks resolved |
| `package` | string or null | the dpkg package owning `realpath` |
| `source` | string or null | where `path` was found: `path`, `nghdl:NGHDL_HOME`, `cosim:IVERILOG`, `bundled`, `venv`, `env:<VAR>` |
| `facts` | object | tool-specific: `backend` (ghdl), `provenance` (ngspice-nghdl), `libvvp` (iverilog) |
| `also[]` | list of objects | `{state, reason}` for lower-ranked states that also apply |
| `next_step` | string | what to do about it; `""` when healthy |
| `doctor_ok` | bool or null | eSim's doctor verdict for this tool; null if it has no check or was not run |

`doctor` adds:

| Key | Type | Meaning |
|---|---|---|
| `doctor.available` | bool | eSim's doctor could be imported and run |
| `doctor.reason` | string | why not, when `available` is false |
| `doctor.findings[]` | list of objects | `{key, label, ok, path, detail, hint, flows}`, one per ToolchainCheck `Check` |
| `doctor.disagreements` | list of strings | tools where esimtm and the doctor disagree about health |

## `log`

```json
{"schema_version": 1, "log": "/home/u/.esim-tm/actions.jsonl", "entries": [ ... ]}
```

Each entry is one line of the action log (see `src/esimtm/log.py`):
`ts` (UTC, `YYYY-MM-DDTHH:MM:SSZ`), `argv`, `command`, `platform`, `esim`,
`tools` (tool name to state name) and `exit_code`.

## `plan` and `install`

`esimtm --json plan --profile P` prints
`{"schema_version": 1, "command": "plan", "plan": {...}, "exit_code": 0}`.
`esimtm --json install ...` prints one object with `command` `"install"`,
`dry_run`, `plan`, `ran` (one `{n, kind, tools, backend, ok, seconds}` per
action run), `failed` (`{message, command}` or null), `after` (tool name to
state name, after installing) and `exit_code`. Human-readable progress goes
to stderr when `--json` is given.

`plan` object:

| Key | Type | Meaning |
|---|---|---|
| `profile` | string | `analog`, `digital` or `full` (D15) |
| `release` | string or null | the Ubuntu release planned for |
| `required` | list of strings | the tools the profile needs OK |
| `refresh_package_lists` | list of strings or null | the `apt-get update` command, run once, when any apt action installs |
| `actions[]` | list of objects | automatic actions, in the order they run (below) |
| `held[]` | list of objects | `manual` and `approval-needed` items, never run automatically |
| `needs_sudo`, `needs_network` | bool | for the automatic actions as a whole |

Each action: `kind` (`install`, `reinstall`, `switch-variant`, `fix-path`,
`manual`, `approval-needed`, `quarantine`), `tools`, `backend` (`apt`,
`delegate`, `config`, `manual`, `quarantine`, `download` on Windows), `automatic`, `reason`, `commands` (argv lists, in
order), `after` (argv lists run after a config edit), `cwd`, `packages`,
`purge`, `fallback` (apt packages tried if the tool is still not OK
afterwards), `ppa`, `config_edit` (`{path, section, key, value}` or null),
`venv`, `pip`, `quarantine` (the unowned file a `quarantine` action moves,
else null; only with `--quarantine-unowned`), `needs_sudo`, `needs_network`,
`download` (text, e.g. `"27.4 MB"`, `"nothing to download"` or `"unknown (...)"`).

The action log also gets `{"event": "action", "phase": "start"|"end", ...}`
records for every action `install` runs.

## `verify` and `status --deep`

`esimtm --json verify [--profile P]` prints
`{"schema_version": 1, "command": "verify", "profile": P or null, "checks": [...], "exit_code": N}`.
`status --deep` (text or JSON) adds the same `checks` list to the status
document, and a failed check makes its tool `BROKEN` (reason "check <name>
failed: ...", the earlier state kept in `also`).

Each check: `check` (`ngspice`, `codemodels`, `ghdl`, `verilator`, `icarus`,
`kicad`, `python`, and `kicad-gui` only with `--gui`), `tool`, `ok`, `ran`
(false: the tool is not installed, or an optional check could not run here,
e.g. `"skipped: needs xvfb-run and xwininfo ..."`; nothing ran), `message`,
`seconds`, `command` (the last argv run), `rc`, `tail` (the last lines of its
output).

## `quarantine list`, `quarantine restore`

`esimtm --json quarantine list` prints
`{"schema_version": 1, "command": "quarantine list", "entries": [...], "exit_code": 0}`;
`quarantine restore` prints `{..., "command": "quarantine restore", "restored": {...}}`.
Each entry: `id` (the UTC time directory under `~/.esim-tm/quarantine/`),
`tool`, `path` (where the file was), `mode`, `uid`, `gid`, `size`, `sha256`,
`symlink` (moved as a link), `why`, `shadows` (the packaged copy behind it),
`stored`, `moved`. The action log gets
`{"event": "quarantine", "phase": "moved"|"restored", "id", "path", ...}`.

## `config show`, `config apply`, `config rollback`

Each prints one object with `schema_version` 1, `command` (`"config show"`,
`"config apply"` or `"config rollback"`) and `exit_code`
(`src/esimtm/config.py` lists the codes). Human-readable progress goes to
stderr when `--json` is given.

`config show`:

| Key | Type | Meaning |
|---|---|---|
| `files[]` | list of objects | `name` (`esim` or `nghdl`), `path`, `exists`, `parse_error` (string or null), `entries[]` |
| `files[].entries[]` | list of objects | `section`, `key`, `raw` (as written), `value` (as eSim reads it, or null), `error` |
| `findings[]` | list of objects | `file`, `code`, `level` (`problem` or `note`), `message`, `fix` (string or null) |
| `effective[]` | list of objects | per tool: `tool`, `path`, `source`; for iverilog also `vvp`, `vvp_source`, `libdir`, `libvvp` |
| `snapshots` | list of strings | snapshot ids, oldest first |

`config apply`: `dry_run`, `changes[]` (`file`, `section`, `key`, `old`,
`new`, `reason`), `snapshot` (the id saved before writing, or null),
`regressions` (tools a change made unhealthy; the snapshot was then
restored), `findings[]` (as above, after writing), `state_changes` (tool to
`[before, after]` state names).

`config rollback`: `snapshots[]` (with `--list`: `id`, `created`, `reason`,
`directory`, `files[]` of `name`, `path`, `existed`, `sha256`, `mode`),
`restored` (the id restored, or null), `saved` (the id of the snapshot of
the files as they were just before restoring), `files[]` (`path`,
`identical`: the file now matches the snapshot byte for byte).

The action log gets one record per config command: `command`, `argv`,
`exit_code`, and for `apply` the `changes` and `snapshot`, for `rollback`
`restored` and `saved`.

## `check-updates` and `update`

`esimtm --json check-updates` prints `{"schema_version": 1, "command":
"check-updates", "refreshed", "tools": [...], "exit_code"}`. Each tool:

| Key | Type | Meaning |
|---|---|---|
| `tool` | string | manifest name |
| `status` | string | `up-to-date`, `update-available`, `update-beyond-tested`, `not-managed`, `not-installed` |
| `reason` | string | one sentence; for updates, each `package installed -> target` |
| `tested_max` | string or null | from the manifest |
| `installed` | string or null | the tool's version (as `status` reports it) |
| `available` | string or null | the version `update` would install (upstream; the whole Debian version when only the packaging changed) |
| `newest` | string or null | the newest version apt offers, when it is past the tested maximum |
| `packages[]` | list of objects | `package`, `installed`, `candidate`, `target` (or null), `newest`, `beyond_tested` (Debian versions) |
| `unknown_packages` | list of strings | packages apt does not know on this machine |

`esimtm --json update ...` prints `command` `"update"`, `dry_run`,
`allow_untested`, `tools` (as above), `ran` (`{tool, pins}` per apt command
run), `failed` (`{tool, message, command}` or null), `after` (tool name to
state name) and `exit_code`.

## On Windows (D21)

The same documents and keys, with these differences:

- `platform.os_id` is `"windows"`, `platform.version_id` is the Windows
  version (`"10.0.26200"`), and `platform.support` is `"install"` on
  Windows 10/11.
- A flow the install cannot run by its own design has `ready: false`, an
  empty `blocked_by`, and a `reason` that starts with
  `"not available on this install: "`.
- A check that does not apply on Windows (`verilator`), or that serves a flow
  the install cannot run (`codemodels` on the official ngspice), has
  `ran: false` and the reason in `message`.
- `plan.actions[].backend` is `"download"` for a piece staged from eSim's
  pinned files; `plan.release` is `"windows"`.
- `config show` has `files[]` (`name`, `path`, `exists`, `entries[]` with
  `section`, `key`, `value`), `findings[]` (`level`, `message`), `effective[]`
  (one object per ESIM_* override: `name`, `scope` (`"user (HKCU)"` or
  `"this process"`), `value`, `kind`, `ok`, `note`), and `snapshots[]`.
- `check-updates` has `tools[]` with `tool`, `status` (`up-to-date`,
  `update-available`, `not-installed` or `not-managed`), `installed`,
  `available` (eSim's pinned version), `reason`, and an empty `packages`.
