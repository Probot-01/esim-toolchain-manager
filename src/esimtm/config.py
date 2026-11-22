"""``esimtm config``: show eSim's two config files, fix them, and undo a fix.

    esimtm [--json] config show
    esimtm [--json] config apply [--set SECTION.KEY=VALUE ...] [--yes] [--dry-run] [--allow-root]
    esimtm [--json] config rollback [ID] [--list] [--yes] [--allow-root]

The files (both per user, never anything under /usr/share):

  ~/.esim/config.ini   [eSim] eSim_HOME and keys derived from it
                       (install-eSim.sh createConfigFile, IE:755-768)
  ~/.nghdl/config.ini  [NGHDL] NGHDL_HOME, DIGITAL_MODEL, RELEASE; [SRC];
                       [COSIM] IVERILOG, VVP, IVERILOG_LIB
                       (install-nghdl.sh createConfigFile, IN:432-459)

``show`` prints every key (as written and as eSim reads it), the problems
found in each file, and the binary eSim will run for each tool with where
that choice came from (eSim's own resolution order, as the probes mirror it).

``apply`` repairs ~/.nghdl/config.ini so it says what eSim's installer would
have written, for the parts that are on disk:
  - [NGHDL] NGHDL_HOME, when it is missing or names no ngspice build and a
    build is found (eval F8); DIGITAL_MODEL and RELEASE when missing;
  - [COSIM] IVERILOG, VVP, IVERILOG_LIB, when the iverilog eSim resolves has
    no libvvp, or a key names a file that is gone, and eSim's own Icarus build
    (<NGHDL_HOME>/iverilog, with libvvp) is there (eval F5).
~/.esim/config.ini is only checked: eSim runs from the launcher's tree, so a
stale eSim_HOME breaks no flow (eval F9). ``--set eSim.eSim_HOME=TREE``
changes it when asked to, as ``--set`` can change any known key.

Every write goes like this:
  1. both files are copied to ~/.esim-tm/snapshots/<UTC timestamp>/ with
     their SHA-256 and mode; the newest 10 snapshots are kept;
  2. each file is rewritten with a line-based edit (comments, key order and
     eSim's %(NGHDL_HOME)s interpolations survive) and replaced atomically;
  3. the tools are probed again; if a tool that was healthy is not any more,
     the snapshot is restored and the exit code is 3.

``rollback`` restores a snapshot (the newest, or ID) byte for byte, after
first saving the current files as a new snapshot, so a rollback can itself
be rolled back. A file that did not exist when the snapshot was taken is
removed.

A file or directory esimtm cannot write (typically root-owned, from an old
``sudo`` run) is reported with the ``chown`` that fixes it; esimtm never
escalates by itself.

Exit codes: 0 done or nothing to do, 1 problems remain (show, apply) or the
snapshot is damaged or missing (rollback), 2 usage error, 3 a write failed or
made a tool worse and was undone, 4 refused (root without --allow-root, no
terminal without --yes, declined, or a file esimtm may not write).
"""

from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
import posixpath
import re
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from esimtm.esim_locator import APP_ENTRY, Issue
from esimtm.executors.config_edit import atomic_write_bytes, set_ini_key
from esimtm.log import ActionLog, log_dir
from esimtm.probes import DEFAULT_NGHDL_DIR, has_libvvp

if TYPE_CHECKING:  # pragma: no cover
    from esimtm.cli import Host, Snapshot

EXIT_OK, EXIT_PROBLEMS, EXIT_USAGE, EXIT_UNDONE, EXIT_REFUSED = 0, 1, 2, 3, 4
SCHEMA_VERSION = 1
KEEP_SNAPSHOTS = 10
SNAPSHOT_DIR = "snapshots"
SNAPSHOT_INFO = "snapshot.json"

# name -> path under $HOME. "esim" first: the order of every listing.
FILES = {"esim": ".esim/config.ini", "nghdl": ".nghdl/config.ini"}

# Keys ``--set`` may change: file, and whether the value is a file, a directory
# or an eSim tree. Anything else is a typo until the manifest says otherwise.
KNOWN_KEYS: dict[tuple[str, str], tuple[str, str]] = {
    ("eSim", "eSim_HOME"): ("esim", "tree"),
    ("NGHDL", "NGHDL_HOME"): ("nghdl", "dir"),
    ("NGHDL", "DIGITAL_MODEL"): ("nghdl", "dir"),
    ("NGHDL", "RELEASE"): ("nghdl", "dir"),
    ("SRC", "SRC_HOME"): ("nghdl", "dir"),
    ("COSIM", "IVERILOG"): ("nghdl", "file"),
    ("COSIM", "VVP"): ("nghdl", "file"),
    ("COSIM", "IVERILOG_LIB"): ("nghdl", "dir"),
}
# What install-nghdl.sh writes besides NGHDL_HOME (IN:438-439), relative to it.
NGHDL_DERIVED = {"DIGITAL_MODEL": "src/xspice/icm", "RELEASE": "release"}
# install-eSim.sh's keys derived from eSim_HOME (IE:762-766).
ESIM_DERIVED = ("LICENSE", "KicadLib", "IMAGES", "VERSION", "MODELICA_MAP_JSON")
NGSPICE_IN_BUILD = "install_dir/bin/ngspice"
# Keys eSim's NGHDL and NgVeri read with ConfigParser.get and no fallback, so a
# missing one stops them (NoOptionError): nghdl/src/model_generation.py:48-51,
# nghdl/src/ngspice_ghdl.py:86-89, src/maker/ModelGeneration.py:378-381,
# src/maker/NgVeri.py:78-81. NGHDL_HOME has its own findings below.
REQUIRED_NGHDL_KEYS = (("NGHDL", "DIGITAL_MODEL"), ("NGHDL", "RELEASE"),
                       ("SRC", "SRC_HOME"), ("SRC", "LICENSE"))  # fmt: skip
# Directories those flows build in or copy from: DIGITAL_MODEL holds the code
# models (model_generation.py:197), RELEASE is where `make install` runs
# (ngspice_ghdl.py:836, ModelGeneration.py:2083), SRC_HOME has src/ghdlserver
# (ngspice_ghdl.py:692). LICENSE is only printed, and a missing file is non-fatal
# (ngspice_ghdl.py:90-95), so it is not checked as a path.
NGHDL_BUILD_DIRS = (("NGHDL", "DIGITAL_MODEL"), ("NGHDL", "RELEASE"), ("SRC", "SRC_HOME"))
# The eSim flows a config problem blocks, by (file, finding code). Tool states
# come from probes; these are the flows that read the files directly.
NGHDL_FLOWS = ("nghdl", "ngveri")
FLOWS_BY_CODE = {
    ("nghdl", "MISSING"): NGHDL_FLOWS,
    ("nghdl", "UNPARSEABLE"): NGHDL_FLOWS,
    ("nghdl", "NGHDL_HOME_MISSING"): NGHDL_FLOWS,
    # NGHDL_HOME set but holding no ngspice binary: NGHDL runs that ngspice; NgVeri only
    # builds in RELEASE (ModelGeneration.py:2203-2240), checked as PATH_MISSING below
    ("nghdl", "NGHDL_HOME_STALE"): ("nghdl",),
    ("nghdl", "INTERPOLATION"): NGHDL_FLOWS,
    ("nghdl", "KEY_MISSING"): NGHDL_FLOWS,
    ("nghdl", "PATH_MISSING"): NGHDL_FLOWS,
    ("nghdl", "COSIM_NO_LIBVVP"): ("dcosim",),
    # NgVeri's KiCad symbol step reads Appconfig.lib_loc, which eSim's maker sets
    # only when ~/.esim/config.ini has [eSim] eSim_HOME (src/maker/Appconfig.py:26-28,
    # src/maker/createkicad.py:46): without it the build stops with AttributeError.
    ("esim", "MISSING"): ("ngveri",),
    ("esim", "UNPARSEABLE"): ("ngveri",),
    ("esim", "ESIM_HOME_UNSET"): ("ngveri",),
}
# What install-eSim.sh writes in ~/.esim/config.ini (IE:760-766), besides eSim_HOME.
ESIM_WRITTEN = {"LICENSE": "%(eSim_HOME)s/LICENSE",
                "KicadLib": "%(eSim_HOME)s/library/kicadLibrary",
                "IMAGES": "%(eSim_HOME)s/images",
                "VERSION": "%(eSim_HOME)s/VERSION",
                "MODELICA_MAP_JSON":
                    "%(eSim_HOME)s/library/ngspicetoModelica/Mapping.json"}  # fmt: skip


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _euid() -> int:
    geteuid = getattr(os, "geteuid", None)
    return geteuid() if geteuid else -1


# ------------------------------------------------------------------ reading
@dataclass(frozen=True)
class Entry:
    section: str
    key: str
    raw: str  # as written in the file
    value: str | None  # as eSim reads it (interpolated); None if that fails
    error: str | None = None


@dataclass(frozen=True)
class ConfigFile:
    name: str  # "esim" or "nghdl"
    path: str  # on the machine looked at (~ expanded)
    exists: bool
    data: bytes | None
    parse_error: str | None
    entries: tuple[Entry, ...]

    @property
    def text(self) -> str:
        return (self.data or b"").decode("utf-8", errors="replace")

    def raw(self, section: str, key: str) -> str | None:
        """The key's value as written, or None when absent or empty."""
        for e in self.entries:
            if e.section == section and e.key.lower() == key.lower():
                return e.raw or None
        return None

    def value(self, section: str, key: str) -> str | None:
        for e in self.entries:
            if e.section == section and e.key.lower() == key.lower():
                return e.value or None
        return None


def _read_all(fs, path: str) -> bytes | None:
    real = fs.real_path(path)
    if real is not None:
        try:
            return Path(real).read_bytes()
        except OSError:
            return None
    text = fs.read_text(path)
    return text.encode("utf-8") if text is not None else None


def read_config(fs, home: str, name: str) -> ConfigFile:
    """One of the two files, parsed the way eSim parses it (ConfigParser, default
    interpolation), keeping each value as written too."""
    path = posixpath.join(home, FILES[name])
    data = _read_all(fs, path) if fs.is_file(path) else None
    if data is None:
        return ConfigFile(name, path, fs.is_file(path), None, None, ())
    text = data.decode("utf-8", errors="replace")
    parser = configparser.ConfigParser()  # exactly eSim's parser: keys lowercased
    try:
        parser.read_string(text, source=path)
    except configparser.Error as exc:
        first = str(exc).splitlines()[0]
        return ConfigFile(name, path, True, data, first, ())
    spelled = configparser.ConfigParser(interpolation=None, strict=False)
    spelled.optionxform = str  # only to show eSim_HOME as written
    try:
        spelled.read_string(text)
        names = {(s, k.lower()): k for s in spelled.sections() for k in spelled.options(s)}
    except configparser.Error:
        names = {}
    entries = []
    for section in parser.sections():
        for key in parser.options(section):
            shown = names.get((section, key), key)
            raw = parser.get(section, key, raw=True)
            try:
                entries.append(Entry(section, shown, raw, parser.get(section, key)))
            except configparser.Error as exc:
                entries.append(Entry(section, shown, raw, None, _why_unreadable(exc)))
    return ConfigFile(name, path, True, data, None, tuple(entries))


def _why_unreadable(exc: configparser.Error) -> str:
    """ConfigParser's interpolation error, in a few words."""
    m = re.search(r"interpolation key '([^']+)' which is not a valid option name", str(exc))
    if m:
        return f"%({m.group(1)})s is not set in this section"
    return str(exc).splitlines()[0]


def read_configs(fs, home: str) -> dict[str, ConfigFile]:
    return {name: read_config(fs, home, name) for name in FILES}


# ------------------------------------------------------------------ checks
@dataclass(frozen=True)
class Finding:
    file: str  # "esim" or "nghdl"
    code: str
    level: str  # "problem" (a flow breaks or esimtm cannot write) or "note"
    message: str
    fix: str | None = None


def write_problem(fs, path: str) -> str | None:
    """Why this user cannot replace ``path`` atomically, or None if it can (or the
    machine is only described). Replacing needs a writable file and directory."""
    real = fs.real_path(path)
    if real is None:
        return None
    me = _euid()
    target = Path(real)
    if target.exists():
        st = target.stat()
        if (me >= 0 and st.st_uid != me) or not os.access(target, os.W_OK):
            return f"{path} belongs to uid {st.st_uid}, not to you"
    parent = target.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    st = parent.stat()
    if (me >= 0 and st.st_uid != me and not os.access(parent, os.W_OK)) or not os.access(
        parent, os.W_OK | os.X_OK
    ):
        return f"directory {parent} is not writable by you (uid {st.st_uid} owns it)"
    return None


def chown_fix(home: str, name: str) -> str:
    folder = posixpath.dirname(posixpath.join("~", FILES[name]))
    return f'sudo chown -R "$USER": {folder}'


def _is_build(fs, home_dir: str | None) -> bool:
    return bool(home_dir) and fs.is_file(posixpath.join(home_dir, NGSPICE_IN_BUILD))


def find_nghdl_build(fs, home: str, nghdl: ConfigFile) -> str | None:
    """An NGHDL build: NGHDL_HOME if it holds one, else install-nghdl.sh's default place."""
    for candidate in (nghdl.value("NGHDL", "NGHDL_HOME"), posixpath.join(home, DEFAULT_NGHDL_DIR)):
        if _is_build(fs, candidate):
            return candidate
    return None


def icarus_prefix(fs, build: str | None) -> str | None:
    """eSim's own Icarus build (install-nghdl.sh ICARUS_PREFIX, IN:93), if it has libvvp."""
    if not build:
        return None
    prefix = posixpath.join(build, "iverilog")
    ok = (
        fs.is_file(posixpath.join(prefix, "bin", "iverilog"))
        and fs.is_file(posixpath.join(prefix, "bin", "vvp"))
        and has_libvvp(fs, posixpath.join(prefix, "lib"))
    )
    return prefix if ok else None


def check(fs, home: str, files: Mapping[str, ConfigFile], snap: Snapshot) -> list[Finding]:
    """Problems and notes for both files, most important first within each file."""
    out: list[Finding] = []
    esim, nghdl = files["esim"], files["nghdl"]

    # ~/.esim/config.ini
    tree = esim_tree(fs, snap, nghdl)
    write_fix = (
        "esimtm config apply"
        if tree
        else "rerun eSim's installer, or `esimtm config apply --set eSim.eSim_HOME=<tree>`"
    )
    if not esim.exists:
        out.append(
            Finding(
                "esim",
                "MISSING",
                "problem",
                f"{esim.path} does not exist: eSim starts, but NgVeri stops (its KiCad"
                " symbol step needs [eSim] eSim_HOME, src/maker/Appconfig.py:26-28) and the"
                " Modelica converter cannot find its map",
                write_fix,
            )
        )
    elif esim.parse_error:
        out.append(
            Finding(
                "esim",
                "UNPARSEABLE",
                "problem",
                f"{esim.path} does not parse ({esim.parse_error}); eSim reads none of it",
                "fix it by hand, or `esimtm config rollback`",
            )
        )
    else:
        if esim.raw("eSim", "eSim_HOME") is None:
            out.append(
                Finding(
                    "esim",
                    "ESIM_HOME_UNSET",
                    "problem",
                    "[eSim] eSim_HOME is not set: NgVeri stops (its KiCad symbol step needs it,"
                    " src/maker/Appconfig.py:26-28)",
                    write_fix,
                )
            )
        loc = snap.location
        for f in loc.findings:
            if f.issue in (Issue.ESIM_HOME_STALE, Issue.HOME_MISMATCH):
                tree = loc.launcher_home if _tree_ok(fs, loc.launcher_home) else None
                fix = f"esimtm config apply --set eSim.eSim_HOME={tree}" if tree else None
                out.append(Finding("esim", f.issue.value, "note", f.message, fix))
        for e in esim.entries:
            if e.section == "eSim" and e.key in ESIM_DERIVED:
                if e.value is None:
                    out.append(
                        Finding(
                            "esim",
                            "INTERPOLATION",
                            "problem",
                            f"[eSim] {e.key} = {e.raw} cannot be read: {e.error}",
                        )
                    )
                elif not fs.exists(e.value):
                    out.append(
                        Finding(
                            "esim",
                            "PATH_MISSING",
                            "note",
                            f"[eSim] {e.key} names {e.value}, which does not exist",
                        )
                    )

    # ~/.nghdl/config.ini
    build = find_nghdl_build(fs, home, nghdl)
    if not nghdl.exists:
        out.append(
            Finding(
                "nghdl",
                "MISSING",
                "problem",
                f"{nghdl.path} does not exist: eSim then runs the first ngspice on"
                " PATH and finds no NGHDL build",
                "esimtm config apply" if build else "esimtm install --profile digital",
            )
        )
    elif nghdl.parse_error:
        out.append(
            Finding(
                "nghdl",
                "UNPARSEABLE",
                "problem",
                f"{nghdl.path} does not parse ({nghdl.parse_error}); every lookup"
                " eSim makes in it falls back",
                "fix it by hand, or `esimtm config rollback`",
            )
        )
    else:
        home_value = nghdl.value("NGHDL", "NGHDL_HOME")
        # keys written as %(NGHDL_HOME)s fail to read when NGHDL_HOME is gone: one finding
        follows = [
            e
            for e in nghdl.entries
            if e.value is None and home_value is None and "%(nghdl_home)s" in e.raw.lower()
        ]
        also = (
            (
                f"; {', '.join(e.key for e in follows)} cannot be read either"
                " (they are written as %(NGHDL_HOME)s/...)"
            )
            if follows
            else ""
        )
        if home_value is None:
            out.append(
                Finding(
                    "nghdl",
                    "NGHDL_HOME_MISSING",
                    "problem",
                    "[NGHDL] NGHDL_HOME is not set: eSim runs the first ngspice on"
                    " PATH, not its NGHDL build (CosimConfig.ngspice_binary)" + also,
                    "esimtm config apply" if build else "esimtm install --profile digital",
                )
            )
        elif not _is_build(fs, home_value):
            out.append(
                Finding(
                    "nghdl",
                    "NGHDL_HOME_STALE",
                    "problem",
                    f"[NGHDL] NGHDL_HOME = {home_value} holds no {NGSPICE_IN_BUILD}",
                    "esimtm config apply" if build else "esimtm install --profile digital",
                )
            )
        for e in nghdl.entries:
            if e.value is None and e not in follows:
                out.append(
                    Finding(
                        "nghdl",
                        "INTERPOLATION",
                        "problem",
                        f"[{e.section}] {e.key} = {e.raw} cannot be read: {e.error}",
                    )
                )
        present = {(e.section, e.key.lower()) for e in nghdl.entries}
        for section, key in REQUIRED_NGHDL_KEYS:
            if (section, key.lower()) in present:
                continue
            rel = NGHDL_DERIVED.get(key)
            if section == "SRC":
                fixable = bool(src_home_for(fs, snap) or nghdl.value("SRC", "SRC_HOME"))
            else:
                fixable = bool(build and rel and fs.is_dir(posixpath.join(build, rel)))
            out.append(
                Finding(
                    "nghdl",
                    "KEY_MISSING",
                    "problem",
                    f"[{section}] {key} is not set: eSim's NGHDL and NgVeri read it with"
                    " no fallback and stop (NoOptionError, nghdl/src/model_generation.py:48-51)",
                    "esimtm config apply"
                    if fixable
                    else "add it as eSim's installer writes it"
                    " (nghdl/install-nghdl.sh:436-443), or `esimtm config rollback`",
                )
            )
        for section, key in NGHDL_BUILD_DIRS:
            value = nghdl.value(section, key)
            if value and not fs.is_dir(value):
                out.append(
                    Finding(
                        "nghdl",
                        "PATH_MISSING",
                        "problem",
                        f"[{section}] {key} = {value} is not a directory; eSim's NGHDL and"
                        " NgVeri build there",
                        "fix it by hand, or `esimtm config rollback`",
                    )
                )
        for key, kind in (("IVERILOG", "file"), ("VVP", "file"), ("IVERILOG_LIB", "dir")):
            value = nghdl.value("COSIM", key)
            if value and not (fs.is_file(value) if kind == "file" else fs.is_dir(value)):
                out.append(
                    Finding(
                        "nghdl",
                        "COSIM_STALE",
                        "note",
                        f"[COSIM] {key} = {value} does not exist; eSim skips it"
                        " silently and searches on",
                        "esimtm config apply" if icarus_prefix(fs, build) else None,
                    )
                )
        iv = snap.observations.get("iverilog")
        if iv is not None and iv.present and not iv.facts.get("libvvp"):
            prefix = icarus_prefix(fs, build)
            if prefix and not (iv.binary or "").startswith(prefix + "/"):
                out.append(
                    Finding(
                        "nghdl",
                        "COSIM_NO_LIBVVP",
                        "problem",
                        f"eSim resolves iverilog to {iv.binary}, which has no libvvp"
                        f" (d_cosim is off), while {prefix} has one",
                        "esimtm config apply",
                    )
                )

    for name, cfg in files.items():
        why = write_problem(fs, cfg.path)
        if why:
            out.append(
                Finding(
                    name,
                    "NOT_WRITABLE",
                    "problem",
                    f"{why}; esimtm will not write it and will not use sudo",
                    chown_fix(home, name),
                )
            )
    return out


def _esim_changes(esim: ConfigFile, tree: str | None) -> list[Change]:
    """What install-eSim.sh writes in ~/.esim/config.ini (IE:760-766), when the file or
    its eSim_HOME is missing and the eSim tree is known."""
    if not tree or esim.parse_error or esim.raw("eSim", "eSim_HOME") is not None:
        return []
    out = [Change("esim", "eSim", "eSim_HOME", None, tree, "eSim_HOME is not set; NgVeri needs it")]
    for key, value in ESIM_WRITTEN.items():
        if esim.raw("eSim", key) is None:
            out.append(Change("esim", "eSim", key, None, value, "install-eSim.sh writes it"))
    return out


def esim_config_changes(
    fs, home: str, snap: Snapshot, tree_hint: str | None = None
) -> list[Change]:
    """The ~/.esim/config.ini part of ``config apply``, for ``install``: the same changes,
    with ``--esim-home`` as a last way to know the tree."""
    files = read_configs(fs, home)
    tree = esim_tree(fs, snap, files["nghdl"]) or (tree_hint if _tree_ok(fs, tree_hint) else None)
    return _esim_changes(files["esim"], tree)


def write_changes(fs, env: Mapping[str, str], changes: Sequence[Change], label: str):
    """Snapshot both files, then write ``changes`` atomically, as ``config apply`` does.
    Returns the snapshot; on a failed write the snapshot is restored and OSError raised."""
    home = env.get("HOME") or "/root"
    files = read_configs(fs, home)
    saved = save_snapshot(fs, files, snapshots_dir(env), label)
    try:
        by_file: dict[str, list[Change]] = {}
        for c in changes:
            by_file.setdefault(c.file, []).append(c)
        for name, items in by_file.items():
            real = Path(fs.real_path(files[name].path))
            real.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(real, render_file(files[name], items))
    except OSError:
        restore(fs, saved)
        raise
    return saved


def esim_tree(fs, snap: Snapshot, nghdl: ConfigFile | None = None) -> str | None:
    """The eSim tree to write as [eSim] eSim_HOME: the one eSim's launcher runs, the
    one the locator found, or the tree eSim's nghdl installer recorded as its
    [SRC] SRC_HOME (= <tree>/nghdl, IN:84 and IN:441), for a downloaded tree with
    no launcher."""
    loc = snap.location
    src = nghdl.value("SRC", "SRC_HOME") if nghdl else None
    recorded = posixpath.dirname(src.rstrip("/")) if src else None
    for tree in (loc.launcher_home, loc.tree, recorded):
        if _tree_ok(fs, tree):
            return tree
    return None


def src_home_for(fs, snap: Snapshot) -> str | None:
    """[SRC] SRC_HOME as install-nghdl.sh writes it: the eSim tree's nghdl/ directory
    (`src_dir`, nghdl/install-nghdl.sh:441), if this machine has one."""
    tree = snap.location.tree
    if not tree:
        return None
    src = posixpath.join(tree, "nghdl")
    return src if fs.is_dir(src) else None


def _tree_ok(fs, tree: str | None) -> bool:
    return bool(tree) and fs.is_file(posixpath.join(tree, APP_ENTRY))


# ------------------------------------------------------------------ changes
@dataclass(frozen=True)
class Change:
    file: str
    section: str
    key: str
    old: str | None  # as written; None if absent
    new: str
    reason: str

    def describe(self) -> str:
        was = f" (was {self.old})" if self.old is not None else " (new key)"
        return f"[{self.section}] {self.key} = {self.new}{was}"


class UsageError(Exception):
    pass


def parse_sets(items: Sequence[str]) -> list[tuple[str, str, str]]:
    """``SECTION.KEY=VALUE`` strings to (section, key, value), checked against KNOWN_KEYS."""
    known = {(s.lower(), k.lower()): (s, k) for s, k in KNOWN_KEYS}
    out = []
    for item in items:
        target, sep, value = item.partition("=")
        section, dot, key = target.strip().partition(".")
        if not sep or not dot or not value.strip():
            raise UsageError(f"--set {item!r}: expected SECTION.KEY=VALUE, e.g. COSIM.VVP=/path")
        match = known.get((section.lower(), key.lower()))
        if match is None:
            names = ", ".join(f"{s}.{k}" for s, k in KNOWN_KEYS)
            raise UsageError(f"--set {item!r}: unknown key; known keys: {names}")
        out.append((*match, value.strip()))
    return out


def plan_changes(
    fs,
    home: str,
    files: Mapping[str, ConfigFile],
    snap: Snapshot,
    sets: Sequence[tuple[str, str, str]] = (),
) -> list[Change]:
    """What ``apply`` would write, in order: the ``--set`` values, then the repairs."""
    changes: list[Change] = []
    chosen: set[tuple[str, str]] = set()
    for section, key, value in sets:
        name, kind = KNOWN_KEYS[(section, key)]
        cfg = files[name]
        if cfg.parse_error:
            raise UsageError(f"{cfg.path} does not parse, so esimtm will not edit it")
        ok = {"file": fs.is_file, "dir": fs.is_dir}.get(kind, lambda p: _tree_ok(fs, p))(value)
        if not ok:
            what = {"file": "a file", "dir": "a directory", "tree": "an eSim tree"}[kind]
            raise UsageError(f"--set {section}.{key}: {value} is not {what}")
        old = cfg.raw(section, key)
        if old != value:
            changes.append(Change(name, section, key, old, value, "asked for with --set"))
        chosen.add((section, key))

    if ("eSim", "eSim_HOME") not in chosen:
        changes += _esim_changes(files["esim"], esim_tree(fs, snap, files["nghdl"]))

    nghdl = files["nghdl"]
    if nghdl.parse_error:
        return changes

    def want(section: str, key: str, value: str, reason: str) -> None:
        if (section, key) in chosen:
            return
        old = nghdl.raw(section, key)
        if old != value:
            changes.append(Change("nghdl", section, key, old, value, reason))
        chosen.add((section, key))

    build = find_nghdl_build(fs, home, nghdl)
    current = nghdl.value("NGHDL", "NGHDL_HOME")
    if build and not _is_build(fs, current):
        what = "is not set" if current is None else f"= {current} holds no ngspice build"
        want("NGHDL", "NGHDL_HOME", build, f"NGHDL_HOME {what}; the build is at {build}")
    if build:
        for key, rel in NGHDL_DERIVED.items():
            if nghdl.raw("NGHDL", key) is None and fs.is_dir(posixpath.join(build, rel)):
                want(
                    "NGHDL",
                    key,
                    f"%(NGHDL_HOME)s/{rel}",
                    f"{key} is not set (install-nghdl.sh writes it)",
                )

    src = src_home_for(fs, snap)
    if src and nghdl.raw("SRC", "SRC_HOME") is None:
        want("SRC", "SRC_HOME", src, "SRC_HOME is not set (install-nghdl.sh writes it)")
    if (src or nghdl.value("SRC", "SRC_HOME")) and nghdl.raw("SRC", "LICENSE") is None:
        want(
            "SRC",
            "LICENSE",
            "%(SRC_HOME)s/LICENSE",
            "LICENSE is not set (install-nghdl.sh writes it)",
        )

    prefix = icarus_prefix(fs, build)
    iv = snap.observations.get("iverilog")
    libvvp_ok = bool(iv is not None and iv.facts.get("libvvp"))
    if prefix:
        targets = {
            "IVERILOG": (posixpath.join(prefix, "bin", "iverilog"), fs.is_file),
            "VVP": (posixpath.join(prefix, "bin", "vvp"), fs.is_file),
            "IVERILOG_LIB": (posixpath.join(prefix, "lib"), fs.is_dir),
        }
        for key, (target, exists) in targets.items():
            value = nghdl.value("COSIM", key)
            stale = value is not None and not exists(value)
            if stale:
                want("COSIM", key, target, f"{value} does not exist")
            elif not libvvp_ok and value != target:
                want(
                    "COSIM",
                    key,
                    target,
                    "the iverilog eSim resolves has no libvvp; eSim's Icarus build has",
                )
    return changes


def render_file(cfg: ConfigFile, changes: Sequence[Change]) -> bytes:
    text = cfg.text
    for c in changes:
        text = set_ini_key(text, c.section, c.key, c.new)
    return text.encode("utf-8")


# ---------------------------------------------------------------- snapshots
@dataclass(frozen=True)
class SavedFile:
    name: str
    path: str
    existed: bool
    sha256: str | None
    mode: int | None


@dataclass(frozen=True)
class ConfigSnapshot:
    id: str
    created: str
    reason: str
    files: tuple[SavedFile, ...]
    directory: Path

    def stored(self, name: str) -> Path:
        return self.directory / f"{name}.config.ini"


def snapshots_dir(env: Mapping[str, str]) -> Path:
    return log_dir(env) / SNAPSHOT_DIR


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _mode(fs, path: str) -> int | None:
    real = fs.real_path(path)
    try:
        return os.stat(real).st_mode & 0o7777 if real else None
    except OSError:
        return None


def save_snapshot(
    fs,
    files: Mapping[str, ConfigFile],
    root: Path,
    reason: str,
    clock: Callable[[], str] = _stamp,
    keep: int = KEEP_SNAPSHOTS,
) -> ConfigSnapshot:
    """Copy both files into ``root/<UTC timestamp>/``. The directory is built under a
    hidden name and renamed into place, so a crash never leaves half a snapshot."""
    root.mkdir(parents=True, exist_ok=True)
    base = clock()
    sid, n = base, 1
    while (root / sid).exists():
        n += 1
        sid = f"{base}-{n}"
    partial = root / f".partial-{sid}-{os.getpid()}"
    partial.mkdir()
    try:
        saved = []
        for name, cfg in files.items():
            if cfg.data is not None:
                (partial / f"{name}.config.ini").write_bytes(cfg.data)
            saved.append(
                SavedFile(
                    name,
                    cfg.path,
                    cfg.data is not None,
                    _sha(cfg.data) if cfg.data is not None else None,
                    _mode(fs, cfg.path) if cfg.data is not None else None,
                )
            )
        created = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        info = {
            "id": sid,
            "created": created,
            "reason": reason,
            "files": [vars(s) for s in saved],
        }
        (partial / SNAPSHOT_INFO).write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")
        os.rename(partial, root / sid)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    prune(root, keep)
    return ConfigSnapshot(sid, created, reason, tuple(saved), root / sid)


def list_snapshots(root: Path) -> list[ConfigSnapshot]:
    """Every readable snapshot, oldest first."""
    found = []
    try:
        names = sorted(p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return []
    for name in names:
        try:
            info = json.loads((root / name / SNAPSHOT_INFO).read_text())
            saved = tuple(SavedFile(**f) for f in info["files"])
            found.append(
                ConfigSnapshot(info["id"], info["created"], info["reason"], saved, root / name)
            )
        except (OSError, ValueError, KeyError, TypeError):
            continue
    found.sort(key=lambda s: (s.created, _id_key(s.id)))
    return found


def _id_key(sid: str) -> tuple[str, int]:
    m = re.fullmatch(r"(.*?)(?:-(\d+))?", sid)
    return (m.group(1), int(m.group(2) or 1)) if m else (sid, 1)


def prune(root: Path, keep: int = KEEP_SNAPSHOTS) -> list[str]:
    """Delete all but the newest ``keep`` snapshots. Returns the ids removed."""
    snaps = list_snapshots(root)
    removed = []
    for s in snaps[: max(len(snaps) - keep, 0)]:
        shutil.rmtree(s.directory, ignore_errors=True)
        removed.append(s.id)
    return removed


def damaged(snap: ConfigSnapshot) -> list[str]:
    """Files of the snapshot whose stored copy is missing or does not match its hash."""
    bad = []
    for f in snap.files:
        if not f.existed:
            continue
        try:
            data = snap.stored(f.name).read_bytes()
        except OSError:
            bad.append(f.path)
            continue
        if _sha(data) != f.sha256:
            bad.append(f.path)
    return bad


def restore(fs, snap: ConfigSnapshot) -> list[tuple[str, str]]:
    """Put every file back as it was. Returns (path, what was done) per file changed."""
    done = []
    for f in snap.files:
        real = fs.real_path(f.path)
        if real is None:
            raise OSError(f"cannot write {f.path} on a described machine")
        target = Path(real)
        if f.existed:
            data = snap.stored(f.name).read_bytes()
            if target.exists() and target.read_bytes() == data:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(target, data, f.mode)
            done.append((f.path, "restored"))
        elif target.exists():
            target.unlink()
            done.append((f.path, "removed (it did not exist)"))
    return done


# ---------------------------------------------------------------- the commands
def add_parser(sub: argparse._SubParsersAction) -> None:
    config = sub.add_parser("config", help="show, repair or roll back eSim's config files")
    csub = config.add_subparsers(dest="config_command", metavar="ACTION", required=True)
    csub.add_parser("show", help="every key, the problems found, the paths eSim will use")
    apply = csub.add_parser("apply", help="repair ~/.nghdl/config.ini (snapshot first)")
    apply.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="SECTION.KEY=VALUE",
        help="also set this key (repeatable), e.g. COSIM.VVP=/opt/iv/bin/vvp",
    )
    apply.add_argument("--dry-run", action="store_true", help="show the changes and stop")
    rollback = csub.add_parser("rollback", help="restore a snapshot (default: the newest)")
    rollback.add_argument("id", nargs="?", help="snapshot id (see --list)")
    rollback.add_argument("--list", action="store_true", help="list the snapshots and stop")
    for p in (apply, rollback):
        p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
        p.add_argument("--allow-root", action="store_true", help="allow running as root")


@dataclass
class Context:
    args: argparse.Namespace
    argv: list[str]
    host: Host
    snapshot: Callable[[], Snapshot]
    out: TextIO
    ask: Callable[[str], str] = input
    lines: list[str] = field(default_factory=list)

    @property
    def home(self) -> str:
        return self.host.env.get("HOME") or "/root"

    @property
    def text(self) -> TextIO:
        """Where human-readable progress goes: stderr when stdout carries the JSON."""
        return sys.stderr if self.args.json else self.out

    def say(self, line: str = "") -> None:
        print(line, file=self.text)

    def emit(self, doc: dict[str, Any]) -> None:
        if self.args.json:
            print(
                json.dumps({"schema_version": SCHEMA_VERSION, **doc}, indent=2, sort_keys=True),
                file=self.out,
            )

    def log(self, record: dict[str, Any]) -> None:
        try:
            ActionLog.for_env(self.host.env).write({"argv": self.argv, **record})
        except OSError as exc:
            print(f"esimtm: warning: cannot write the action log: {exc}", file=sys.stderr)


def run(
    args: argparse.Namespace,
    argv: list[str],
    host: Host,
    snapshot: Callable[[], Snapshot],
    out: TextIO,
    ask: Callable[[str], str] = input,
) -> int:
    ctx = Context(args, argv, host, snapshot, out, ask)
    command = {"show": cmd_show, "apply": cmd_apply, "rollback": cmd_rollback}
    return command[args.config_command](ctx)


def _short(path: str | None, home: str) -> str:
    if not path:
        return "-"
    if home not in ("", "/") and (path == home or path.startswith(home.rstrip("/") + "/")):
        return "~" + path[len(home.rstrip("/")) :]
    return path


def _refusal(ctx: Context, dry_run: bool = False) -> str | None:
    if ctx.host.platform.root and not ctx.args.allow_root:
        return (
            "refusing to run as root: these files belong to your user, and writing them as"
            " root leaves them root-owned (run as your user, or pass --allow-root)"
        )
    if not ctx.args.yes and not dry_run and not ctx.host.tty:
        return "no terminal to confirm on: rerun with --yes"
    return None


def _confirm(ctx: Context, question: str) -> bool:
    if ctx.args.yes:
        return True
    return ctx.ask(f"\n{question} [y/N] ").strip().lower() in ("y", "yes")


def _effective(snap: Snapshot) -> list[dict[str, Any]]:
    rows = []
    for name, obs in snap.observations.items():
        row: dict[str, Any] = {"tool": name, "path": obs.binary, "source": obs.source}
        if name == "iverilog":
            vvp = obs.facts.get("vvp")
            row["vvp"] = vvp.path if vvp else None
            row["vvp_source"] = vvp.source if vvp else None
            row["libdir"] = obs.facts.get("libdir")
            row["libvvp"] = bool(obs.facts.get("libvvp"))
        rows.append(row)
    return rows


def _finding_json(f: Finding) -> dict[str, Any]:
    return {"file": f.file, "code": f.code, "level": f.level, "message": f.message, "fix": f.fix}


def _change_json(c: Change) -> dict[str, Any]:
    return {
        "file": c.file,
        "section": c.section,
        "key": c.key,
        "old": c.old,
        "new": c.new,
        "reason": c.reason,
    }


def _snapshot_json(s: ConfigSnapshot) -> dict[str, Any]:
    return {
        "id": s.id,
        "created": s.created,
        "reason": s.reason,
        "directory": str(s.directory),
        "files": [vars(f) for f in s.files],
    }


def cmd_show(ctx: Context) -> int:
    host, home = ctx.host, ctx.home
    snap = ctx.snapshot()
    files = read_configs(host.fs, home)
    findings = check(host.fs, home, files, snap)
    code = EXIT_PROBLEMS if any(f.level == "problem" for f in findings) else EXIT_OK
    effective = _effective(snap)
    snaps = list_snapshots(snapshots_dir(host.env))
    if ctx.args.json:
        ctx.emit(
            {
                "command": "config show",
                "files": [
                    {
                        "name": c.name,
                        "path": c.path,
                        "exists": c.exists,
                        "parse_error": c.parse_error,
                        "entries": [vars(e) for e in c.entries],
                    }
                    for c in files.values()
                ],
                "findings": [_finding_json(f) for f in findings],
                "effective": effective,
                "snapshots": [s.id for s in snaps],
                "exit_code": code,
            }
        )
    else:
        say = ctx.say
        for c in files.values():
            state = "missing" if not c.exists else "does not parse" if c.parse_error else ""
            say(f"{_short(c.path, home)}" + (f"  ({state})" if state else ""))
            section = None
            for e in c.entries:
                if e.section != section:
                    section = e.section
                    say(f"  [{section}]")
                shown = e.raw if e.value == e.raw else f"{e.raw}  ->  {e.value or e.error}"
                say(f"    {e.key} = {shown}")
            say()
        say("Paths eSim will use (its own lookup order):")
        width = max(len(r["tool"]) for r in effective) if effective else 4
        for r in effective:
            where = _short(r["path"], home) if r["path"] else "not found"
            say(f"  {r['tool']:<{width}}  {where}" + (f"  ({r['source']})" if r["source"] else ""))
            if r["tool"] == "iverilog" and r["path"]:
                vvp = _short(r["vvp"], home) if r["vvp"] else "not found"
                libvvp = "has libvvp" if r["libvvp"] else "no libvvp: d_cosim is off"
                say(f"  {'vvp':<{width}}  {vvp}" + (f"  ({r['vvp_source']})" if r["vvp"] else ""))
                lib = _short(r["libdir"], home) if r["libdir"] else "none"
                say(f"  {'libdir':<{width}}  {lib}  ({libvvp})")
        say()
        if findings:
            say("Findings:")
            for f in findings:
                say(f"  {f.level}: {_short(files[f.file].path, home)}: {f.message}")
                if f.fix:
                    say(f"    fix: {f.fix}")
        else:
            say("No problems found in either file.")
        if snaps:
            say(
                f"\n{len(snaps)} snapshot(s); newest {snaps[-1].id}"
                " (`esimtm config rollback --list`)."
            )
    ctx.log({"command": "config show", "findings": [f.code for f in findings], "exit_code": code})
    return code


def cmd_apply(ctx: Context) -> int:
    args, host, home = ctx.args, ctx.host, ctx.home
    refusal = _refusal(ctx, args.dry_run)
    if refusal:
        print(f"esimtm: {refusal}", file=sys.stderr)
        return EXIT_REFUSED
    try:
        sets = parse_sets(args.set)
        before = ctx.snapshot()
        files = read_configs(host.fs, home)
        changes = plan_changes(host.fs, home, files, before, sets)
    except UsageError as exc:
        print(f"esimtm: {exc}", file=sys.stderr)
        return EXIT_USAGE
    doc: dict[str, Any] = {
        "command": "config apply",
        "dry_run": args.dry_run,
        "changes": [_change_json(c) for c in changes],
        "snapshot": None,
        "regressions": [],
        "findings": [],
        "exit_code": None,
    }

    def finish(code: int, **extra: Any) -> int:
        doc.update(extra, exit_code=code)
        ctx.emit(doc)
        ctx.log(
            {
                "command": "config apply",
                "changes": [c.describe() for c in changes],
                "snapshot": doc["snapshot"],
                "exit_code": code,
            }
        )
        return code

    if not changes:
        findings = check(host.fs, home, files, before)
        problems = [f for f in findings if f.level == "problem"]
        ctx.say("Nothing to change.")
        for f in problems:
            ctx.say(f"  still a problem: {f.message}" + (f" (fix: {f.fix})" if f.fix else ""))
        return finish(
            EXIT_PROBLEMS if problems else EXIT_OK, findings=[_finding_json(f) for f in findings]
        )
    by_file: dict[str, list[Change]] = {}
    for c in changes:
        by_file.setdefault(c.file, []).append(c)
    ctx.say("Changes:")
    for name, items in by_file.items():
        ctx.say(f"  {_short(files[name].path, home)}" + ("" if files[name].exists else " (new)"))
        for c in items:
            ctx.say(f"    {c.describe()}")
            ctx.say(f"      because {c.reason}")
    if args.dry_run:
        return finish(EXIT_OK)
    blocked = [(n, write_problem(host.fs, files[n].path)) for n in by_file]
    blocked = [(n, why) for n, why in blocked if why]
    for name, why in blocked:
        print(f"esimtm: {why}. Fix it with:\n  {chown_fix(home, name)}", file=sys.stderr)
    if blocked or any(host.fs.real_path(files[n].path) is None for n in by_file):
        if not blocked:
            print("esimtm: this machine is only described; nothing can be written", file=sys.stderr)
        return finish(EXIT_REFUSED)
    if not _confirm(ctx, f"Write these {len(changes)} change(s)?"):
        ctx.say("Cancelled; nothing was changed.")
        return finish(EXIT_REFUSED)

    root = snapshots_dir(host.env)
    try:
        saved = save_snapshot(host.fs, files, root, "before config apply")
    except OSError as exc:
        print(
            f"esimtm: cannot save a snapshot in {root}: {exc}; nothing was changed", file=sys.stderr
        )
        return finish(EXIT_REFUSED)
    doc["snapshot"] = saved.id
    ctx.say(f"\nSnapshot {saved.id} saved in {_short(str(saved.directory), home)}.")
    try:
        for name, items in by_file.items():
            real = Path(host.fs.real_path(files[name].path))
            real.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(real, render_file(files[name], items))
            ctx.say(f"Wrote {_short(files[name].path, home)}.")
    except OSError as exc:
        restore(host.fs, saved)
        ctx.say(f"esimtm: writing failed ({exc}); snapshot {saved.id} was restored")
        return finish(EXIT_UNDONE)

    after = ctx.snapshot()
    worse = [
        t
        for t, s in before.states.items()
        if s.state.healthy and t in after.states and not after.states[t].state.healthy
    ]
    if worse:
        restore(host.fs, saved)
        detail = ", ".join(f"{t} {after.states[t].state.name}" for t in worse)
        ctx.say(f"\nesimtm: the change made {detail}; snapshot {saved.id} was restored.")
        return finish(EXIT_UNDONE, regressions=worse)
    findings = check(host.fs, home, read_configs(host.fs, home), after)
    problems = [f for f in findings if f.level == "problem"]
    moved = {
        t: [before.states[t].state.name, s.state.name]
        for t, s in after.states.items()
        if t in before.states and before.states[t].state is not s.state
    }
    for tool, (old, new) in moved.items():
        ctx.say(f"{tool}: {old} -> {new}")
    for f in problems:
        ctx.say(f"Still a problem: {f.message}" + (f" (fix: {f.fix})" if f.fix else ""))
    if after.problems:
        ctx.say("Tools with problems remain; `esimtm doctor` gives the next steps.")
    ctx.say(f"Undo with: esimtm config rollback {saved.id}")
    return finish(
        EXIT_PROBLEMS if problems else EXIT_OK,
        findings=[_finding_json(f) for f in findings],
        state_changes=moved,
    )


def cmd_rollback(ctx: Context) -> int:
    args, host, home = ctx.args, ctx.host, ctx.home
    root = snapshots_dir(host.env)
    snaps = list_snapshots(root)
    doc: dict[str, Any] = {
        "command": "config rollback",
        "snapshots": [],
        "restored": None,
        "saved": None,
        "files": [],
        "exit_code": None,
    }

    def finish(code: int) -> int:
        doc["exit_code"] = code
        ctx.emit(doc)
        if not args.list:
            ctx.log(
                {
                    "command": "config rollback",
                    "restored": doc["restored"],
                    "saved": doc["saved"],
                    "exit_code": code,
                }
            )
        return code

    if args.list:
        doc["snapshots"] = [_snapshot_json(s) for s in snaps]
        if not snaps:
            ctx.say(f"No snapshots in {_short(str(root), home)}.")
        for s in reversed(snaps):
            had = ", ".join(_short(f.path, home) for f in s.files if f.existed) or "no files"
            ctx.say(f"{s.id}  {s.reason}  ({had})")
        return finish(EXIT_OK)
    if not snaps:
        print(f"esimtm: no snapshots in {root}; nothing to roll back", file=sys.stderr)
        return finish(EXIT_PROBLEMS)
    if args.id:
        target = next((s for s in snaps if s.id == args.id), None)
        if target is None:
            ids = ", ".join(s.id for s in reversed(snaps))
            print(f"esimtm: no snapshot {args.id}; there are: {ids}", file=sys.stderr)
            return finish(EXIT_USAGE)
    else:
        target = snaps[-1]
    refusal = _refusal(ctx)
    if refusal:
        print(f"esimtm: {refusal}", file=sys.stderr)
        return finish(EXIT_REFUSED)
    bad = damaged(target)
    if bad:
        print(
            f"esimtm: snapshot {target.id} is damaged ({', '.join(bad)} missing or changed);"
            " nothing was restored",
            file=sys.stderr,
        )
        return finish(EXIT_PROBLEMS)
    files = read_configs(host.fs, home)
    plan = []
    for f in target.files:
        cur = files[f.name].data
        if f.existed:
            same = cur is not None and _sha(cur) == f.sha256
            plan.append((f, "unchanged" if same else "restore"))
        else:
            plan.append((f, "unchanged" if cur is None else "remove"))
    todo = [(f, what) for f, what in plan if what != "unchanged"]
    ctx.say(f"Snapshot {target.id} ({target.reason}, {target.created}):")
    for f, what in plan:
        ctx.say(f"  {_short(f.path, home)}: {what}")
    if not todo:
        ctx.say("The files already match it; nothing to do.")
        doc["restored"] = target.id
        return finish(EXIT_OK)
    blocked = [(f.name, write_problem(host.fs, f.path)) for f, _ in todo]
    blocked = [(n, why) for n, why in blocked if why]
    for name, why in blocked:
        print(f"esimtm: {why}. Fix it with:\n  {chown_fix(home, name)}", file=sys.stderr)
    if blocked:
        return finish(EXIT_REFUSED)
    if not _confirm(ctx, f"Restore {len(todo)} file(s) from {target.id}?"):
        ctx.say("Cancelled; nothing was changed.")
        return finish(EXIT_REFUSED)
    try:
        saved = save_snapshot(host.fs, files, root, f"before rollback to {target.id}")
    except OSError as exc:
        print(
            f"esimtm: cannot save a snapshot in {root}: {exc}; nothing was changed", file=sys.stderr
        )
        return finish(EXIT_REFUSED)
    doc["saved"] = saved.id
    try:
        done = restore(host.fs, target)
    except OSError as exc:
        restore(host.fs, saved)
        ctx.say(f"esimtm: restoring failed ({exc}); the files were put back as they were")
        return finish(EXIT_UNDONE)
    doc["restored"] = target.id
    now = read_configs(host.fs, home)
    for f in target.files:
        cur = now[f.name].data
        identical = (cur is None) if not f.existed else (cur is not None and _sha(cur) == f.sha256)
        doc["files"].append({"path": f.path, "identical": identical})
    for path, what in done:
        ctx.say(f"{_short(path, home)}: {what}")
    ctx.say(
        f"The current files were saved first as {saved.id}"
        f" (`esimtm config rollback {saved.id}` undoes this)."
    )
    if not all(f["identical"] for f in doc["files"]):
        ctx.say("esimtm: warning: a file does not match the snapshot after restoring")
        return finish(EXIT_PROBLEMS)
    return finish(EXIT_OK)
