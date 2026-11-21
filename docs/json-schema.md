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
