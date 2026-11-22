"""Opt-in quarantine of unowned files that shadow a managed tool (eval F2, F6).

esimtm never deletes a file that no package owns (D13). With
``install --quarantine-unowned`` it may *move* such a file aside, so that the
packaged copy behind it on PATH is the one eSim finds, and put it back later:

    esimtm install --profile full --quarantine-unowned   # shown in the plan, asked first
    esimtm quarantine list
    esimtm quarantine restore [ID]                      # byte-identical, original mode/owner

A file is a candidate only if all of these hold (``candidates``):
  - it is the binary eSim would run for a managed tool, found on PATH (never a
    config-named or bundled path, and nothing outside that tool's PATH hits);
  - dpkg owns neither it nor its real path (so a symlink into a package's files
    is never touched), checked again with ``dpkg -S`` right before moving;
  - a package-owned copy of the same tool comes later on PATH: moving the file
    lets eSim reach the packaged tool.

Each quarantine is a directory ~/.esim-tm/quarantine/<UTC time>/ holding the
file and quarantine.json (original path, mode, uid, gid, size, SHA-256, why).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import shutil
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from esimtm.log import ActionLog, log_dir

if TYPE_CHECKING:  # pragma: no cover
    from esimtm.cli import Host, Snapshot

EXIT_OK, EXIT_PROBLEMS, EXIT_USAGE, EXIT_ROLLED_BACK, EXIT_REFUSED = 0, 1, 2, 3, 4
INFO = "quarantine.json"
SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Candidate:
    tool: str
    path: str  # the unowned file, as found on PATH
    shadows: str  # the package-owned copy behind it
    package: str  # the package that owns the copy behind it
    why: str


def candidates(snap: Snapshot) -> list[Candidate]:
    """The unowned PATH binaries that shadow a packaged copy of a managed tool."""
    out = []
    for name, state in snap.states.items():
        obs = snap.observations.get(name)
        if state.state.healthy or obs is None or not obs.present or obs.source != "path":
            continue
        if obs.package:  # owned (by itself or through its real path): never
            continue
        hits = list(obs.path_hits)
        first = next((i for i, c in enumerate(hits) if c.path == obs.binary), None)
        if first is None:
            continue  # not one of this tool's PATH hits: never
        owned = next((c for c in hits[first + 1 :] if c.exists and c.package), None)
        if owned is None:
            continue  # nothing packaged behind it: moving it would leave no tool
        out.append(
            Candidate(
                name,
                obs.binary,
                owned.path,
                owned.package,
                f"{obs.binary} belongs to no package and runs before {owned.path}"
                f" (package {owned.package}): {state.state.name}, {state.reason}",
            )
        )
    return out


def quarantine_dir(env: Mapping[str, str]) -> Path:
    return log_dir(env) / "quarantine"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _content(path: str | Path) -> bytes:
    """What a quarantine keeps and checks: a file's bytes, or a symlink's target (a
    symlink is moved as a link, never followed)."""
    if os.path.islink(path):
        return b"symlink:" + os.fsencode(os.readlink(path))
    return Path(path).read_bytes()


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


class QuarantineError(Exception):
    pass


def move(host: Host, cand: Candidate, emit: Callable[[str], None]) -> Path:
    """Move ``cand.path`` into a new quarantine directory; returns it. Raises
    QuarantineError (nothing moved) when a safety check fails."""
    path = cand.path
    if not os.path.lexists(path):
        raise QuarantineError(f"{path} is gone: nothing to move")
    if os.path.isdir(path):
        raise QuarantineError(f"{path} is a directory: only a single file is ever moved")
    owner = host.runner.run(["dpkg", "-S", path])
    if owner.ok and owner.stdout.strip():
        raise QuarantineError(f"{path} is owned by a package ({owner.stdout.strip()}): not moved")
    real = os.path.realpath(path)
    if real != path:
        owner = host.runner.run(["dpkg", "-S", real])
        if owner.ok and owner.stdout.strip():
            raise QuarantineError(f"{path} links to {real}, which a package owns: not moved")
    try:
        st = os.lstat(path)
        data = _content(path)
    except OSError as exc:
        raise QuarantineError(f"cannot read {path}: {exc}") from exc
    target = quarantine_dir(host.env) / _stamp()
    target.mkdir(parents=True)
    stored = target / posixpath.basename(path)
    info = {
        "schema_version": SCHEMA_VERSION,
        "tool": cand.tool,
        "path": path,
        "mode": st.st_mode & 0o7777,
        "uid": st.st_uid,
        "gid": st.st_gid,
        "size": len(data),
        "sha256": _sha(data),
        "symlink": os.path.islink(path),
        "why": cand.why,
        "shadows": cand.shadows,
        "stored": stored.name,
        "moved": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (target / INFO).write_text(json.dumps(info, indent=2) + "\n")
    if os.access(posixpath.dirname(path), os.W_OK):
        try:
            shutil.move(path, stored)
        except OSError as exc:
            shutil.rmtree(target, ignore_errors=True)
            raise QuarantineError(f"cannot move {path}: {exc}") from None
    else:  # the file stays root-owned inside the quarantine; restore puts it back as it was
        res = host.runner.run(["sudo", "mv", "--", path, str(stored)])
        if not res.ok:
            shutil.rmtree(target, ignore_errors=True)
            raise QuarantineError(f"sudo mv {path} failed (exit {res.rc}): {res.stderr.strip()}")
    emit(f"moved {path} to {stored} (restore: esimtm quarantine restore {target.name})")
    ActionLog(log_dir(host.env)).write({"event": "quarantine", "phase": "moved", "id": target.name,
                                        "tool": cand.tool, "path": path})  # fmt: skip
    return target


@dataclass(frozen=True)
class Entry:
    id: str
    directory: Path
    info: dict


def entries(env: Mapping[str, str]) -> list[Entry]:
    root = quarantine_dir(env)
    out = []
    for d in sorted(root.iterdir()) if root.is_dir() else ():
        try:
            info = json.loads((d / INFO).read_text())
        except (OSError, ValueError):
            continue
        out.append(Entry(d.name, d, info))
    return out


def restore(host: Host, entry: Entry, emit: Callable[[str], None]) -> None:
    info = entry.info
    path, stored = info["path"], entry.directory / info["stored"]
    if os.path.lexists(path):
        raise QuarantineError(f"{path} exists again; not overwritten (move it away first)")
    link = bool(info.get("symlink"))
    if _sha(_content(stored)) != info["sha256"]:
        raise QuarantineError(f"{stored} changed in quarantine (SHA-256 differs): not restored")
    if os.access(posixpath.dirname(path), os.W_OK):
        shutil.move(stored, path)
        if not link:  # a symlink has no mode of its own; chmod would follow it
            os.chmod(path, info["mode"])
    else:
        steps = [["sudo", "mv", "--", str(stored), path],
                 ["sudo", "chown", "-h", f"{info['uid']}:{info['gid']}", path]]
        if not link:
            steps.append(["sudo", "chmod", format(info["mode"], "o"), path])
        for argv in steps:
            res = host.runner.run(argv)
            if not res.ok:
                raise QuarantineError(f"{' '.join(argv)} failed (exit {res.rc}): {res.stderr}")
    if _sha(_content(path)) != info["sha256"]:
        raise QuarantineError(f"{path} does not match the quarantined bytes after restore")
    (entry.directory / INFO).rename(entry.directory / "restored.json")
    shutil.rmtree(entry.directory, ignore_errors=True)
    emit(f"restored {path} (mode {format(info['mode'], 'o')}, uid {info['uid']}:{info['gid']})")
    ActionLog(log_dir(host.env)).write({"event": "quarantine", "phase": "restored",
                                        "id": entry.id, "path": path})  # fmt: skip


# ------------------------------------------------------------------ CLI
def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("quarantine", help="list or restore files install moved aside")
    q = p.add_subparsers(dest="quarantine_command", metavar="ACTION", required=True)
    q.add_parser("list", help="the quarantined files")
    r = q.add_parser("restore", help="put a quarantined file back (default: the newest)")
    r.add_argument("id", nargs="?", help="a quarantine id from `quarantine list`")
    r.add_argument("--yes", action="store_true", help="do not ask for confirmation")


def run(
    args: argparse.Namespace, host: Host, out: TextIO, ask: Callable[[str], str] = input
) -> int:
    found = entries(host.env)
    if args.quarantine_command == "list":
        if args.json:
            doc = {"schema_version": SCHEMA_VERSION, "command": "quarantine list",
                   "entries": [{"id": e.id, **e.info} for e in found],
                   "exit_code": EXIT_OK}  # fmt: skip
            print(json.dumps(doc, indent=2, sort_keys=True), file=out)
            return EXIT_OK
        if not found:
            print("Nothing is quarantined.", file=out)
        for e in found:
            i = e.info
            print(f"{e.id}  {i['path']}  ({i['tool']}, mode {format(i['mode'], 'o')},"
                  f" {i['size']} bytes)\n    why: {i['why']}", file=out)  # fmt: skip
        return EXIT_OK
    if not found:
        print("esimtm: nothing is quarantined", file=sys.stderr)
        return EXIT_PROBLEMS
    chosen = next((e for e in found if e.id == args.id), None) if args.id else found[-1]
    if chosen is None:
        print(f"esimtm: no quarantine {args.id!r} (see `esimtm quarantine list`)", file=sys.stderr)
        return EXIT_USAGE
    text = sys.stderr if args.json else out
    if not args.yes:
        if not host.tty:
            print("esimtm: no terminal to confirm on: rerun with --yes", file=sys.stderr)
            return EXIT_REFUSED
        answer = ask(f"Put {chosen.info['path']} back? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Cancelled; nothing was changed.", file=text)
            return EXIT_REFUSED
    try:
        restore(host, chosen, lambda line: print(line, file=text))
    except QuarantineError as exc:
        print(f"esimtm: {exc}", file=sys.stderr)
        return EXIT_ROLLED_BACK
    if args.json:
        doc = {"schema_version": SCHEMA_VERSION, "command": "quarantine restore",
               "restored": {"id": chosen.id, **chosen.info}, "exit_code": EXIT_OK}  # fmt: skip
        print(json.dumps(doc, indent=2, sort_keys=True), file=out)
    return EXIT_OK


def plan_lines(cands: list[Candidate], qdir: Path) -> list[str]:
    return [f"  move {c.path} to {qdir}/<time>/ ({c.tool}): {c.why}" for c in cands]


def json_list(cands: list[Candidate]) -> list[dict[str, Any]]:
    return [{"tool": c.tool, "path": c.path, "shadows": c.shadows, "package": c.package,
             "why": c.why} for c in cands]  # fmt: skip
