"""Change one key in one of eSim's ini files, safely.

Before a file is touched, a copy goes to ``<log dir>/backups/<name>.<timestamp>``.
The new content is written to a temporary file in the same directory and
moved over the original with os.replace, so a crash leaves either the old
file or the new one, never half of each. ``rollback()`` restores every file
this editor changed, newest first.

The edit is line-based, not a ConfigParser round trip, so comments, key order
and eSim's ``%(NGHDL_HOME)s`` interpolations survive exactly.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from esimtm.executors import ExecError
from esimtm.planner import ConfigEdit

_SECTION = re.compile(r"^\s*\[([^\]]+)\]\s*$")


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


def set_ini_key(text: str, section: str, key: str, value: str) -> str:
    """``text`` with ``key = value`` in ``[section]``: replaced if present, else added
    as the section's first key; the section is appended if missing."""
    lines = text.splitlines()
    key_re = re.compile(rf"^\s*{re.escape(key)}\s*[=:]", re.IGNORECASE)
    current = None
    header_at = None
    for i, line in enumerate(lines):
        m = _SECTION.match(line)
        if m:
            current = m.group(1).strip()
            if current == section and header_at is None:
                header_at = i
            continue
        if current == section and key_re.match(line):
            lines[i] = f"{key} = {value}"
            return "\n".join(lines) + "\n"
    if header_at is None:
        lines += ([""] if lines and lines[-1].strip() else []) + [f"[{section}]"]
        header_at = len(lines) - 1
    lines.insert(header_at + 1, f"{key} = {value}")
    return "\n".join(lines) + "\n"


def _default_mode() -> int:
    """0o666 minus the umask: the mode ``open()`` would give a new file."""
    mask = os.umask(0)
    os.umask(mask)
    return 0o666 & ~mask


def atomic_write_bytes(path: Path, data: bytes, mode: int | None = None) -> None:
    """Replace ``path`` with ``data`` so that a crash leaves the old file or the new one.

    The data goes to a temporary file in the same directory, is flushed to
    disk, and is moved over ``path`` with os.replace (one rename). ``mode`` is
    the new file's permission bits; by default an existing file keeps its own
    and a new one gets what ``open()`` would give it (mkstemp would make 0600).
    """
    path = Path(path)
    if mode is None:
        mode = path.stat().st_mode & 0o7777 if path.exists() else _default_mode()
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def atomic_write(path: Path, text: str) -> None:
    atomic_write_bytes(Path(path), text.encode("utf-8"))


class ConfigEditor:
    def __init__(self, backup_dir: Path, clock: Callable[[], str] = _stamp):
        self.backup_dir = Path(backup_dir)
        self.clock = clock
        self.changed: list[tuple[Path, str | None]] = []  # (file, original text or None)

    def apply(self, edit: ConfigEdit) -> Path | None:
        """Make the edit. Returns the backup written (None if the file did not exist)."""
        path = Path(edit.path)
        try:
            original = path.read_text(encoding="utf-8") if path.exists() else None
            backup = None
            if original is not None:
                self.backup_dir.mkdir(parents=True, exist_ok=True)
                backup = self.backup_dir / f"{path.name}.{self.clock()}"
                backup.write_text(original, encoding="utf-8")
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(path, set_ini_key(original or "", edit.section, edit.key, edit.value))
        except OSError as exc:
            raise ExecError(f"cannot {edit.describe()}: {exc}") from None
        self.changed.append((path, original))
        return backup

    def rollback(self) -> list[Path]:
        """Undo every edit made by this editor, newest first. Returns the files restored."""
        restored = []
        for path, original in reversed(self.changed):
            if original is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write(path, original)
            restored.append(path)
        self.changed.clear()
        return restored
