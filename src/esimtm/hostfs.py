"""Read-only access to the filesystem, behind one small interface.

Probes and the eSim locator ask questions such as "is this an executable
file?", "where does this symlink end up?", "what is in this directory?". They
ask them through a ``HostFS`` (the real filesystem) or a ``FakeFS`` (an
in-memory tree), so every check can be unit-tested against a described
machine instead of the one running the tests.

Nothing here writes. Paths are absolute POSIX strings. The one module that
writes (esimtm.config) asks ``real_path`` where a path lives on this disk:
the path itself for ``HostFS``, None for a ``FakeFS`` (a described machine
has nowhere to write), and the mounted directory for an ``OverlayFS``.
"""

from __future__ import annotations

import fnmatch
import os
import posixpath
from collections.abc import Iterable, Mapping

ELF_MAGIC = b"\x7fELF"
MAX_LINKS = 40


class HostFS:
    """The real filesystem."""

    def real_path(self, path: str) -> str | None:
        return path

    def exists(self, path: str) -> bool:
        return os.path.lexists(path)

    def is_file(self, path: str) -> bool:
        return os.path.isfile(path)

    def is_dir(self, path: str) -> bool:
        return os.path.isdir(path)

    def is_executable(self, path: str) -> bool:
        return os.path.isfile(path) and os.access(path, os.X_OK)

    def realpath(self, path: str) -> str:
        return os.path.realpath(path)

    def listdir(self, path: str) -> tuple[str, ...] | None:
        try:
            return tuple(sorted(os.listdir(path)))
        except OSError:
            return None

    def read_text(self, path: str) -> str | None:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None

    def read_bytes(self, path: str, limit: int = 4096) -> bytes | None:
        try:
            with open(path, "rb") as fh:
                return fh.read(limit)
        except OSError:
            return None

    def size(self, path: str) -> int | None:
        try:
            return os.path.getsize(path)
        except OSError:
            return None


class FakeFS:
    """An in-memory tree for tests.

    ``files`` maps a path to its content: ``str`` or ``bytes``, or ``None``
    for "exists, content not known" (read_text then returns None, as for an
    unreadable file). ``links`` maps a symlink to its target (absolute, or
    relative to the link's directory). Directories exist when named in
    ``dirs`` or when something lives under them. Every file is executable
    unless listed in ``noexec``.
    """

    def __init__(
        self,
        files: Mapping[str, str | bytes | None] | None = None,
        links: Mapping[str, str] | None = None,
        dirs: Iterable[str] = (),
        noexec: Iterable[str] = (),
    ):
        self.files: dict[str, str | bytes | None] = {_norm(p): v for p, v in (files or {}).items()}
        self.links: dict[str, str] = {_norm(p): t for p, t in (links or {}).items()}
        self.dirs: set[str] = {_norm(d) for d in dirs}
        self.noexec: set[str] = {_norm(p) for p in noexec}

    def add(self, path: str, content: str | bytes | None = None) -> None:
        self.files[_norm(path)] = content

    def real_path(self, path: str) -> str | None:
        return None  # nothing on this disk to write to

    def link(self, path: str, target: str) -> None:
        self.links[_norm(path)] = target

    def realpath(self, path: str) -> str:
        """Resolve every symlink component, like os.path.realpath (missing parts stay as given)."""
        parts = [p for p in _norm(path).split("/") if p]
        resolved = "/"
        hops = 0
        while parts:
            name = parts.pop(0)
            if name == "..":
                resolved = posixpath.dirname(resolved)
                continue
            candidate = posixpath.join(resolved, name)
            target = self.links.get(candidate)
            if target is None:
                resolved = candidate
                continue
            hops += 1
            if hops > MAX_LINKS:  # a loop: give up the way realpath does, unresolved
                return posixpath.join(candidate, *parts)
            base = "/" if target.startswith("/") else resolved
            parts = [
                p for p in posixpath.normpath(posixpath.join(base, target)).split("/") if p
            ] + parts
            resolved = "/"
        return resolved

    def _is_dir_resolved(self, real: str) -> bool:
        if real == "/" or real in self.dirs:
            return True
        prefix = real.rstrip("/") + "/"
        return any(p.startswith(prefix) for p in (*self.files, *self.links, *self.dirs))

    def exists(self, path: str) -> bool:
        p = _norm(path)
        return p in self.links or self.is_file(p) or self.is_dir(p)

    def is_file(self, path: str) -> bool:
        return self.realpath(path) in self.files

    def is_dir(self, path: str) -> bool:
        real = self.realpath(path)
        return real not in self.files and self._is_dir_resolved(real)

    def is_executable(self, path: str) -> bool:
        real = self.realpath(path)
        return real in self.files and real not in self.noexec and _norm(path) not in self.noexec

    def listdir(self, path: str) -> tuple[str, ...] | None:
        real = self.realpath(path)
        if not self.is_dir(real):
            return None
        prefix = "/" if real == "/" else real + "/"
        names = set()
        for p in (*self.files, *self.links, *self.dirs):
            if p.startswith(prefix) and p != real:
                names.add(p[len(prefix) :].split("/", 1)[0])
        return tuple(sorted(names))

    def read_text(self, path: str) -> str | None:
        content = self.files.get(self.realpath(path))
        if isinstance(content, bytes):
            return content.decode("utf-8", errors="replace")
        return content

    def read_bytes(self, path: str, limit: int = 4096) -> bytes | None:
        content = self.files.get(self.realpath(path))
        if content is None:
            return None
        data = content.encode() if isinstance(content, str) else content
        return data[:limit]

    def size(self, path: str) -> int | None:
        content = self.files.get(self.realpath(path))
        if content is None:
            return None
        return len(content.encode() if isinstance(content, str) else content)


class OverlayFS:
    """A FakeFS machine with a few of its directories mounted from real ones.

    ``mounts`` maps a directory of the described machine (``/home/esim/.nghdl``)
    to a real directory (a test's tmp_path). Paths under a mount are read from
    disk and can be written; everything else comes from ``base``. The config
    tests use it: the tools are described, the config files are real.
    """

    def __init__(self, base: FakeFS, mounts: Mapping[str, str]):
        self.base = base
        self.mounts = {_norm(k): os.fspath(v) for k, v in mounts.items()}
        self.host = HostFS()

    def real_path(self, path: str) -> str | None:
        p = _norm(path)
        for virtual, real in self.mounts.items():
            if p == virtual or p.startswith(virtual + "/"):
                return real + p[len(virtual) :]
        return None

    def _pick(self, path: str) -> tuple[HostFS | FakeFS, str]:
        real = self.real_path(path)
        return (self.host, real) if real is not None else (self.base, path)

    def exists(self, path: str) -> bool:
        fs, p = self._pick(path)
        return fs.exists(p)

    def is_file(self, path: str) -> bool:
        fs, p = self._pick(path)
        return fs.is_file(p)

    def is_dir(self, path: str) -> bool:
        fs, p = self._pick(path)
        return fs.is_dir(p)

    def is_executable(self, path: str) -> bool:
        fs, p = self._pick(path)
        return fs.is_executable(p)

    def realpath(self, path: str) -> str:
        return _norm(path) if self.real_path(path) is not None else self.base.realpath(path)

    def listdir(self, path: str) -> tuple[str, ...] | None:
        fs, p = self._pick(path)
        names = fs.listdir(p)
        mounted = {
            posixpath.basename(v) for v in self.mounts if posixpath.dirname(v) == _norm(path)
        }
        if fs is self.base and mounted:
            names = tuple(sorted({*(names or ()), *mounted}))
        return names

    def read_text(self, path: str) -> str | None:
        fs, p = self._pick(path)
        return fs.read_text(p)

    def read_bytes(self, path: str, limit: int = 4096) -> bytes | None:
        fs, p = self._pick(path)
        return fs.read_bytes(p, limit)

    def size(self, path: str) -> int | None:
        fs, p = self._pick(path)
        return fs.size(p)


def _norm(path: str) -> str:
    return posixpath.normpath("/" + path.lstrip("/")) if path else "/"


def glob_names(fs: HostFS | FakeFS, directory: str, pattern: str) -> tuple[str, ...]:
    """Full paths of entries in ``directory`` whose name matches ``pattern`` (any case)."""
    names = fs.listdir(directory) or ()
    pat = pattern.lower()
    return tuple(posixpath.join(directory, n) for n in names if fnmatch.fnmatch(n.lower(), pat))


def elf_intact(fs: HostFS | FakeFS, path: str) -> bool | None:
    """Cheap integrity test for a shared object: is it an ELF file whose section table fits?

    The ELF header names where the section header table sits (e_shoff) and
    how big it is (e_shnum * e_shentsize). The linker writes that table at
    the end of the file, so a file cut short loses it: e_shoff + table size
    is then past the end. Returns True or False, or None when the content
    cannot be read (unknown, not "broken").
    """
    head = fs.read_bytes(path, 64)
    size = fs.size(path)
    if head is None or size is None:
        return None
    if len(head) < 52 or not head.startswith(ELF_MAGIC):
        return False
    is64 = head[4] == 2
    order = "little" if head[5] == 1 else "big"
    if is64:
        if len(head) < 64:
            return False
        shoff = int.from_bytes(head[40:48], order)
        shentsize = int.from_bytes(head[58:60], order)
        shnum = int.from_bytes(head[60:62], order)
    else:
        shoff = int.from_bytes(head[32:36], order)
        shentsize = int.from_bytes(head[46:48], order)
        shnum = int.from_bytes(head[48:50], order)
    return shoff + shentsize * shnum <= size
