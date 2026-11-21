"""Where is eSim, which version is it, and how was it installed?

eSim records its tree in ``~/.esim/config.ini`` (``[eSim] eSim_HOME``), but
that is not the tree it runs from. ``/usr/bin/esim`` execs
``<tree>/src/frontEnd/Application.py``, and eSim anchors its resources to the
running file (``src/maker/Appconfig.py:9-17``; eval fault F9 shows a config
pointing at a deleted tree breaks no flow). So the locator reads both, and
reports both:

  launcher tree  the tree ``/usr/bin/esim`` runs. This one is "active".
  config tree    ``eSim_HOME`` from ``~/.esim/config.ini``.

If they differ, or the config names a tree that is gone, that is reported as
an issue, not an error. Other packagings are detected too: Flatpak
(``flatpak info org.fossee.eSim``), snap (``/snap/bin/esim``) and AppImage
(an ``eSim*.AppImage`` in the usual places). With nothing found the status is
NO_ESIM: esimtm can still manage the tools.

Every input is injected (filesystem, runner, environment), so tests describe
a machine instead of using this one.
"""

from __future__ import annotations

import configparser
import enum
import os
import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass

from esimtm.hostfs import FakeFS, HostFS, glob_names
from esimtm.runner import FakeRunner, Runner

LAUNCHERS = ("/usr/bin/esim", "/usr/local/bin/esim")
FLATPAK_ID = "org.fossee.eSim"
SNAP_BIN = "/snap/bin/esim"
SNAP_CURRENT = "/snap/esim/current"
APPIMAGE_PATTERN = "esim*.appimage"
APP_ENTRY = "src/frontEnd/Application.py"

# 2.6 launcher (install-eSim.sh createDesktopStartScript):
#   exec "/home/u/.esim/env/bin/python3" "/home/u/eSim/src/frontEnd/Application.py" "$@"
_EXEC_LINE = re.compile(
    r'^\s*exec\s+"?([^"\s]+)"?\s+"?([^"\s]+)/src/frontEnd/Application\.py"?', re.M
)
# Older launchers cd into the tree and run Application.py from there:
#   cd /home/u/eSim/src/frontEnd
#   python3 Application.py
_CD_LINE = re.compile(r'^\s*cd\s+"?([^"\s]+?)/src/frontEnd/?"?\s*$', re.M)
_CD_PYTHON = re.compile(r"^\s*(\S*python3?)\s+Application\.py", re.M)


class Status(enum.Enum):
    FOUND = "found"
    NO_ESIM = "no-esim"
    ESIM_HOME_STALE = "esim-home-stale"  # only a config naming a deleted tree


class Issue(enum.StrEnum):
    ESIM_HOME_STALE = "ESIM_HOME_STALE"  # ~/.esim/config.ini names a tree that is gone
    HOME_MISMATCH = "HOME_MISMATCH"  # config tree != the tree the launcher runs
    LAUNCHER_TARGET_MISSING = "LAUNCHER_TARGET_MISSING"  # /usr/bin/esim runs a tree that is gone
    VERSION_UNREADABLE = "VERSION_UNREADABLE"  # no <tree>/VERSION
    VERSION_MISMATCH = "VERSION_MISMATCH"  # not the version the manifest is for


@dataclass(frozen=True)
class Finding:
    issue: Issue
    message: str
    path: str | None = None


@dataclass(frozen=True)
class EsimInstall:
    kind: str  # "native", "flatpak", "snap", "appimage"
    home: str | None  # the eSim tree (native), or the package location
    version: str | None
    launcher: str | None = None
    python: str | None = None  # the interpreter the launcher uses (native)


@dataclass(frozen=True)
class Location:
    status: Status
    active: EsimInstall | None
    installs: tuple[EsimInstall, ...]
    config_home: str | None
    launcher_home: str | None
    findings: tuple[Finding, ...]
    home_dir: str

    def has(self, issue: Issue) -> bool:
        return any(f.issue is issue for f in self.findings)

    @property
    def tree(self) -> str | None:
        """The native eSim tree in use, if any (what ToolchainCheck and the probes look at)."""
        if self.active and self.active.kind == "native":
            return self.active.home
        return None

    @property
    def venv_python(self) -> str:
        if self.active and self.active.python:
            return self.active.python
        return posixpath.join(self.home_dir, ".esim", "env", "bin", "python3")


def read_ini(fs: HostFS | FakeFS, path: str) -> configparser.ConfigParser | None:
    """Parse an ini file as eSim does (ConfigParser, default interpolation); None if unreadable."""
    text = fs.read_text(path)
    if text is None:
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read_string(text, source=path)
    except configparser.Error:
        return None
    return parser


def ini_get(parser: configparser.ConfigParser | None, section: str, key: str) -> str | None:
    """One value, or None when absent, empty or uninterpolatable (eSim's CosimConfig._cfg_get)."""
    if parser is None:
        return None
    try:
        return parser.get(section, key) or None
    except configparser.Error:
        return None


def parse_launcher(text: str) -> tuple[str | None, str | None]:
    """(python, tree) named by an eSim launcher script, either may be None."""
    m = _EXEC_LINE.search(text)
    if m:
        return m.group(1), m.group(2)
    cd = _CD_LINE.search(text)
    if cd:
        py = _CD_PYTHON.search(text)
        return (py.group(1) if py else None), cd.group(1)
    return None, None


def _is_tree(fs: HostFS | FakeFS, tree: str | None) -> bool:
    return bool(tree) and fs.is_file(posixpath.join(tree, APP_ENTRY))


def read_version(fs: HostFS | FakeFS, tree: str) -> str | None:
    text = fs.read_text(posixpath.join(tree, "VERSION"))
    if not text or not text.strip():
        return None
    return text.strip().splitlines()[0].strip()


def _parse_keyvals(text: str) -> dict[str, str]:
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip():
            values.setdefault(key.strip().lower(), value.strip())
    return values


def _flatpak(runner: Runner | FakeRunner) -> EsimInstall | None:
    res = runner.run(["flatpak", "info", FLATPAK_ID])
    if not res.ok:  # rc 127: no flatpak; rc 1: not installed
        return None
    info = _parse_keyvals(res.stdout)
    return EsimInstall("flatpak", info.get("location"), info.get("version"))


def _snap(fs: HostFS | FakeFS) -> EsimInstall | None:
    if not (fs.is_file(SNAP_BIN) or fs.is_dir(SNAP_CURRENT)):
        return None
    meta = fs.read_text(posixpath.join(SNAP_CURRENT, "meta", "snap.yaml")) or ""
    m = re.search(r"^version:\s*['\"]?([^'\"\s]+)", meta, re.M)
    return EsimInstall("snap", SNAP_CURRENT, m.group(1) if m else None, launcher=SNAP_BIN)


def _appimages(fs: HostFS | FakeFS, home: str) -> list[EsimInstall]:
    found = []
    for d in (
        posixpath.join(home, "Applications"),
        posixpath.join(home, "Downloads"),
        home,
        "/opt",
    ):
        for path in glob_names(fs, d, APPIMAGE_PATTERN):
            if fs.is_file(path):
                found.append(EsimInstall("appimage", path, None, launcher=path))
    return found


def locate(
    fs: HostFS | FakeFS | None = None,
    runner: Runner | FakeRunner | None = None,
    env: Mapping[str, str] | None = None,
    expected_version: str | None = None,
) -> Location:
    """Find every eSim on this machine and say which one is in use."""
    fs = fs or HostFS()
    runner = runner or Runner()
    env = os.environ if env is None else env
    home = env.get("HOME") or "/root"
    findings: list[Finding] = []

    config_path = posixpath.join(home, ".esim", "config.ini")
    config_home = ini_get(read_ini(fs, config_path), "eSim", "eSim_HOME")

    launcher = launcher_home = launcher_python = None
    for candidate in LAUNCHERS:
        text = fs.read_text(candidate) if fs.is_file(candidate) else None
        if text is None:
            continue
        py, tree = parse_launcher(text)
        if tree:
            launcher, launcher_home, launcher_python = candidate, tree, py
            break

    installs: list[EsimInstall] = []
    native_home = None
    if launcher_home and _is_tree(fs, launcher_home):
        native_home = launcher_home
    elif launcher_home:
        findings.append(
            Finding(
                Issue.LAUNCHER_TARGET_MISSING,
                f"{launcher} runs {launcher_home}/{APP_ENTRY}, which does not exist",
                launcher_home,
            )
        )
    if config_home and not _is_tree(fs, config_home):
        findings.append(
            Finding(
                Issue.ESIM_HOME_STALE,
                f"{config_path} sets eSim_HOME = {config_home}, which is not an eSim tree"
                " (eSim runs from the launcher's tree, so this alone breaks no flow)",
                config_home,
            )
        )
    elif config_home and native_home is None:
        native_home = config_home  # no launcher: the config tree is the best we have
    if (
        native_home
        and config_home
        and _is_tree(fs, config_home)
        and fs.realpath(config_home) != fs.realpath(native_home)
    ):
        findings.append(
            Finding(
                Issue.HOME_MISMATCH,
                f"eSim runs from {native_home} (the launcher), but {config_path}"
                f" says eSim_HOME = {config_home}",
                config_home,
            )
        )

    if native_home:
        version = read_version(fs, native_home)
        if version is None:
            findings.append(
                Finding(Issue.VERSION_UNREADABLE, f"no {native_home}/VERSION", native_home)
            )
        elif expected_version and version != expected_version:
            findings.append(
                Finding(
                    Issue.VERSION_MISMATCH,
                    f"eSim {version} found, but this manifest is for eSim {expected_version}",
                    native_home,
                )
            )
        installs.append(EsimInstall("native", native_home, version, launcher, launcher_python))

    for other in (_flatpak(runner), _snap(fs)):
        if other:
            installs.append(other)
    installs += _appimages(fs, home)

    if installs:
        status = Status.FOUND
    elif any(f.issue is Issue.ESIM_HOME_STALE for f in findings):
        status = Status.ESIM_HOME_STALE
    else:
        status = Status.NO_ESIM
    return Location(
        status=status,
        active=installs[0] if installs else None,
        installs=tuple(installs),
        config_home=config_home,
        launcher_home=launcher_home,
        findings=tuple(findings),
        home_dir=home,
    )
