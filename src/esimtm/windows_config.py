"""``config`` and ``check-updates`` on Windows (D21).

eSim's Windows bootstrap rewrites ~/.esim/config.ini and ~/.nghdl/config.ini at
every launch from the install it runs in (windows/windows_bootstrap.py:60-160), so
editing them would not last: ``config show`` reports them, and ``apply`` leaves
them alone. What eSim does not rewrite is the user's environment. CosimConfig
reads ESIM_NGSPICE, ESIM_IVERILOG, ESIM_VVP and ESIM_IVERILOG_LIB first, and
silently skips a value that names nothing (CC:246-258, CC:319-323). A stale
user-level override (HKCU\\Environment) is therefore a silent trap, and
``apply`` removes it (or sets one with ``--set ENV.NAME=VALUE``), after a snapshot.
``rollback`` puts the previous values back exactly.

``check-updates`` compares each installed tool with the version eSim 2.6 pins in
deps-manifest.json; an older one is update-available (``install`` stages the pin).
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from pathlib import PureWindowsPath as WinPath
from typing import TYPE_CHECKING, Any, TextIO

if TYPE_CHECKING:  # pragma: no cover
    from esimtm.cli import Host, Snapshot

EXIT_OK, EXIT_PROBLEMS, EXIT_USAGE, EXIT_ROLLED_BACK, EXIT_REFUSED = 0, 1, 2, 3, 4
SCHEMA_VERSION = 1
# The env overrides eSim reads, and whether each names a file or a directory (CC)
OVERRIDES = {
    "ESIM_NGSPICE": "file",
    "ESIM_IVERILOG": "file",
    "ESIM_VVP": "file",
    "ESIM_IVERILOG_LIB": "dir",
}


class Registry:
    """HKCU\\Environment, the user's own environment variables (no admin needed)."""

    def get_all(self) -> dict[str, str]:  # pragma: no cover - Windows only
        import winreg

        out = {}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                out[name] = str(value)
                i += 1
        return out

    def set(self, name: str, value: str) -> None:  # pragma: no cover - Windows only
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_EXPAND_SZ, value)

    def delete(self, name: str) -> None:  # pragma: no cover - Windows only
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)


def _ok(fs, kind: str, value: str) -> bool:
    return fs.is_file(value) if kind == "file" else fs.is_dir(value)


def overrides(host: Host, reg: Registry) -> list[dict[str, Any]]:
    user = {k.upper(): v for k, v in reg.get_all().items()}
    out = []
    for name, kind in OVERRIDES.items():
        for scope, value in (("user (HKCU)", user.get(name)), ("this process", host.env.get(name))):
            if value:
                good = _ok(host.fs, kind, value)
                out.append(
                    {
                        "name": name,
                        "scope": scope,
                        "value": value,
                        "kind": kind,
                        "ok": good,
                        "note": "" if good else f"names no {kind}: eSim skips it silently",
                    }
                )
    return out


def snapshots_dir(env: Mapping[str, str]) -> Path:
    from esimtm.log import log_dir

    return log_dir(env) / "snapshots"


def _files(host: Host) -> list[dict[str, Any]]:
    from esimtm.windows import read_ini, user_home

    home = user_home(host.env)
    out = []
    for name in (".esim", ".nghdl"):
        path = str(WinPath(home, name, "config.ini"))
        parser = read_ini(host.fs, path)
        entries = []
        if parser is not None:
            for section in parser.sections():
                for key in parser.options(section):
                    entries.append(
                        {
                            "section": section,
                            "key": key,
                            "value": parser.get(section, key, raw=True),
                        }
                    )
        out.append(
            {
                "name": name.strip("."),
                "path": path,
                "exists": host.fs.is_file(path),
                "entries": entries,
            }
        )
    return out


def run(args, argv, host: Host, out: TextIO, reg: Registry | None = None, ask=input) -> int:
    reg = reg or Registry()
    cmd = args.config_command
    if cmd == "show":
        return _show(args, host, out, reg)
    if cmd == "apply":
        return _apply(args, host, out, reg, ask)
    return _rollback(args, host, out, reg, ask)


def _show(args, host, out, reg) -> int:
    files, env = _files(host), overrides(host, reg)
    bad = [e for e in env if not e["ok"]]
    if args.json:
        doc = {
            "schema_version": SCHEMA_VERSION,
            "command": "config show",
            "files": files,
            "findings": [
                {
                    "level": "problem",
                    "message": f"{e['name']} ({e['scope']}) = {e['value']}: {e['note']}",
                }
                for e in bad
            ],
            "effective": env,
            "snapshots": [p.name for p in _snaps(host)],
            "exit_code": EXIT_PROBLEMS if bad else EXIT_OK,
        }
        print(json.dumps(doc, indent=2, sort_keys=True), file=out)
        return doc["exit_code"]
    for f in files:
        print(f"{f['path']}" + ("" if f["exists"] else "  (does not exist)"), file=out)
        for e in f["entries"]:
            print(f"  [{e['section']}] {e['key']} = {e['value']}", file=out)
    print(
        "  (eSim's Windows bootstrap rewrites both files at every launch,"
        " windows_bootstrap.py:60-160)",
        file=out,
    )
    print("\nEnvironment overrides eSim reads first (CosimConfig):", file=out)
    if not env:
        print("  none set", file=out)
    for e in env:
        mark = "ok" if e["ok"] else "PROBLEM: " + e["note"]
        print(f"  {e['name']} ({e['scope']}) = {e['value']}  {mark}", file=out)
    if bad:
        print("\n`esimtm config apply` removes the user-level ones that name nothing.", file=out)
    return EXIT_PROBLEMS if bad else EXIT_OK


def _snaps(host) -> list[Path]:
    root = snapshots_dir(host.env)
    return sorted(p for p in root.iterdir() if (p / "env.json").is_file()) if root.is_dir() else []


def _apply(args, host, out, reg, ask) -> int:
    changes: list[tuple[str, str | None, str | None]] = []  # name, old, new (None = delete)
    user = reg.get_all()
    for item in getattr(args, "set", None) or []:
        key, _, value = item.partition("=")
        section, _, name = key.partition(".")
        if section.upper() != "ENV" or name.upper() not in OVERRIDES:
            print(
                f"esimtm: on Windows --set takes ENV.NAME=VALUE with NAME in"
                f" {', '.join(OVERRIDES)}",
                file=sys.stderr,
            )
            return EXIT_USAGE
        kind = OVERRIDES[name.upper()]
        if not _ok(host.fs, kind, value):
            print(f"esimtm: --set {key}: {value} is not a {kind}", file=sys.stderr)
            return EXIT_USAGE
        changes.append((name.upper(), user.get(name.upper()), value))
    named = {c[0] for c in changes}
    for e in overrides(host, reg):
        if e["scope"].startswith("user") and not e["ok"] and e["name"] not in named:
            changes.append((e["name"], e["value"], None))
    if not changes:
        print("Nothing to change.", file=out)
        return EXIT_OK
    print("Changes to your user environment (HKCU\\Environment):", file=out)
    for name, old, new in changes:
        print(f"  {name}: {old!r} -> {'(removed)' if new is None else repr(new)}", file=out)
    if args.dry_run:
        return EXIT_OK
    if not args.yes:
        if not host.tty:
            print("esimtm: no terminal to confirm on: rerun with --yes", file=sys.stderr)
            return EXIT_REFUSED
        if ask("Write these changes? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Cancelled; nothing was changed.", file=out)
            return EXIT_REFUSED
    sid = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    snap = snapshots_dir(host.env) / sid
    snap.mkdir(parents=True)
    (snap / "env.json").write_text(json.dumps({"before": {n: o for n, o, _ in changes}}, indent=2))
    for name, _, new in changes:
        reg.delete(name) if new is None else reg.set(name, new)
    print(f"Snapshot {sid} saved. Undo with: esimtm config rollback {sid}", file=out)
    print("New windows and programs see the change; ones already open do not.", file=out)
    return EXIT_OK


def _rollback(args, host, out, reg, ask) -> int:
    snaps = _snaps(host)
    if getattr(args, "list", False):
        for p in snaps:
            print(p.name, file=out)
        if not snaps:
            print("No snapshots.", file=out)
        return EXIT_OK
    if not snaps:
        print("esimtm: no snapshots to roll back to", file=sys.stderr)
        return EXIT_PROBLEMS
    chosen = (
        next((p for p in snaps if p.name == args.id), None)
        if getattr(args, "id", None)
        else snaps[-1]
    )
    if chosen is None:
        print(f"esimtm: no snapshot {args.id!r}", file=sys.stderr)
        return EXIT_USAGE
    before = json.loads((chosen / "env.json").read_text())["before"]
    if not args.yes and not host.tty:
        print("esimtm: no terminal to confirm on: rerun with --yes", file=sys.stderr)
        return EXIT_REFUSED
    if not args.yes and ask(f"Restore snapshot {chosen.name}? [y/N] ").strip().lower() not in (
        "y",
        "yes",
    ):
        return EXIT_REFUSED
    current = reg.get_all()
    for name, old in before.items():
        if old is None:
            if name in current:
                reg.delete(name)
        else:
            reg.set(name, old)
    print(f"Restored snapshot {chosen.name}: {', '.join(before)}", file=out)
    return EXIT_OK


# ------------------------------------------------------------------ check-updates
def check_updates(args, host: Host, snap: Snapshot, out: TextIO) -> int:
    from esimtm import versions, windows_install

    win = windows_install.load()
    rows = []
    for name, st in snap.states.items():
        recipe = win.get("install", {}).get(name)
        installed = st.evidence.version
        if recipe is None:
            rows.append(
                (
                    name,
                    "not-managed",
                    installed,
                    None,
                    "from eSim's HDL-toolchain component (MSYS2); updated with eSim's installer",
                )
            )
            continue
        dep = win["_deps"][recipe["dep"]]
        pin = dep.version
        if not installed:
            rows.append(
                (name, "not-installed", None, pin, f"`esimtm install` stages eSim's pin {pin}")
            )
            continue
        pin_num = versions.parse_version(pin, r"(\d+(?:\.\d+)*)")
        older = pin_num is not versions.UNKNOWN and versions.compare(installed, str(pin_num)) < 0
        if older:
            rows.append(
                (
                    name,
                    "update-available",
                    installed,
                    pin,
                    f"eSim 2.6 pins {dep.filename}; `esimtm install` stages it",
                )
            )
        else:
            rows.append((name, "up-to-date", installed, pin, f"eSim 2.6 pins {pin}"))
    code = EXIT_PROBLEMS if any(r[1] == "update-available" for r in rows) else EXIT_OK
    if args.json:
        doc = {
            "schema_version": SCHEMA_VERSION,
            "command": "check-updates",
            "exit_code": code,
            "tools": [
                {
                    "tool": t,
                    "status": s,
                    "installed": i,
                    "available": p,
                    "reason": why,
                    "packages": [],
                }
                for t, s, i, p, why in rows
            ],
        }
        print(json.dumps(doc, indent=2, sort_keys=True), file=out)
        return code
    print(f"{'TOOL':<15}{'STATUS':<18}{'INSTALLED':<12}{'ESIM PIN':<20}", file=out)
    for t, s, i, p, why in rows:
        print(f"{t:<15}{s:<18}{i or '-':<12}{p or '-':<20}\n{'':<15}{why}", file=out)
    return code
