"""What machine are we on, and may esimtm install here?

Reads facts only. It never changes anything, and every input can be
injected (a root directory for the files, the environment, euid, machine
architecture, the dpkg-lock probe), so tests run on fixture files instead of
the host:

  os-release   /etc/os-release, else /usr/lib/os-release (freedesktop.org format)
  WSL          /proc/version contains "microsoft" (any case: WSL1 says "Microsoft",
               WSL2 "microsoft-standard-WSL2"). Note: a Docker container on a WSL2
               host shares that kernel, so it reports WSL too.
  root         os.geteuid() == 0;  SUDO_USER from the environment
  dpkg lock    /var/lib/dpkg/lock-frontend held by another process (an fcntl lock
               test; None when it cannot be told, e.g. not root, or no fcntl)
  arch         platform.machine()

Support levels (D5): Ubuntu 24.04 / 26.04 -> INSTALL; 23.04 / 25.04 -> DETECT_ONLY;
Windows 10 / 11 on x64 -> INSTALL (``detect_windows``, D21: eSim's own Windows
layout, docs/windows-notes.md); anything else, macOS included -> UNSUPPORTED_PLATFORM
(esimtm runs read-only there).
"""

from __future__ import annotations

import enum
import os
import platform as _stdlib_platform
import shlex
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

try:  # POSIX only; on other systems the lock state is simply unknown
    import fcntl
except ImportError:  # pragma: no cover - not reachable on Linux
    fcntl = None  # type: ignore[assignment]

INSTALL_RELEASES = ("24.04", "26.04")
# Installs are tested on x86_64 only: the manifest's package lists, the apt code-model
# path (/usr/lib/x86_64-linux-gnu/ngspice) and eSim's simulator build were measured there.
INSTALL_ARCHES = ("x86_64", "amd64", "AMD64")  # AMD64: platform.machine() on Windows
DETECT_ONLY_RELEASES = ("23.04", "25.04")
OS_RELEASE_PATHS = ("etc/os-release", "usr/lib/os-release")
DPKG_LOCK = "var/lib/dpkg/lock-frontend"


class Support(enum.Enum):
    INSTALL = "install"
    DETECT_ONLY = "detect-only"
    UNSUPPORTED_PLATFORM = "unsupported-platform"


@dataclass(frozen=True)
class OsRelease:
    id: str = ""
    version_id: str = ""
    version_codename: str = ""
    pretty_name: str = ""
    id_like: tuple[str, ...] = ()
    fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class PlatformInfo:
    os: OsRelease | None
    support: Support
    wsl: bool
    root: bool
    sudo_user: str | None
    dpkg_locked: bool | None
    arch: str
    windows: bool = False
    admin: bool = False  # Windows: an elevated (administrator) process

    @property
    def can_install(self) -> bool:
        return self.support is Support.INSTALL and self.arch in INSTALL_ARCHES

    def install_refusal(self, what: str = "install") -> str | None:
        """Why ``what`` (install, update) may not change this machine, or None if it may."""
        if self.support is not Support.INSTALL:
            osr = self.os
            where = (osr.pretty_name or f"{osr.id} {osr.version_id}") if osr else "this OS"
            return (
                f"{what} is not supported on {where} ({self.support.value}); esimtm installs on"
                " Ubuntu 24.04 and 26.04 and on 64-bit Windows 10/11 only. `esimtm status`"
                " still works here."
            )
        if self.arch not in INSTALL_ARCHES:
            return (
                f"{what} is tested on x86_64 only, and this machine is {self.arch};"
                " `esimtm status` still works here."
            )
        return None


def parse_os_release(text: str) -> OsRelease:
    """Parse os-release text: KEY=value lines, values optionally quoted with shell rules."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        try:
            parts = shlex.split(raw, posix=True)
        except ValueError:  # unbalanced quote: keep the raw text rather than fail
            parts = [raw.strip("\"'")]
        values[key.strip()] = " ".join(parts)
    return OsRelease(
        id=values.get("ID", "").lower(),
        version_id=values.get("VERSION_ID", ""),
        version_codename=values.get("VERSION_CODENAME", ""),
        pretty_name=values.get("PRETTY_NAME", ""),
        id_like=tuple(values.get("ID_LIKE", "").split()),
        fields=dict(values),
    )


def read_os_release(root: str | Path = "/") -> OsRelease | None:
    for rel in OS_RELEASE_PATHS:
        path = Path(root) / rel
        try:
            return parse_os_release(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return None


def is_wsl(proc_version: str | None) -> bool:
    return bool(proc_version) and "microsoft" in proc_version.lower()


def support_for(
    osr: OsRelease | None,
    install: tuple[str, ...] = INSTALL_RELEASES,
    detect_only: tuple[str, ...] = DETECT_ONLY_RELEASES,
) -> Support:
    if osr is None or osr.id != "ubuntu":
        return Support.UNSUPPORTED_PLATFORM
    if osr.version_id in install:
        return Support.INSTALL
    if osr.version_id in detect_only:
        return Support.DETECT_ONLY
    return Support.UNSUPPORTED_PLATFORM


def dpkg_lock_held(path: str | Path) -> bool | None:
    """True if another process holds the dpkg frontend lock, False if free, None if unknown.

    Uses the same fcntl lock apt and dpkg take. The probe lock is released
    straight away. Opening the file needs write access (normally root). Without
    it, or without the file, the answer is None, not False.
    """
    if fcntl is None:
        return None
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return None
    try:
        fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    else:
        fcntl.lockf(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _euid() -> int:
    geteuid = getattr(os, "geteuid", None)
    return geteuid() if geteuid else -1


def detect(
    root: str | Path = "/",
    env: Mapping[str, str] | None = None,
    geteuid: Callable[[], int] = _euid,
    machine: Callable[[], str] = _stdlib_platform.machine,
    lock_probe: Callable[[Path], bool | None] = dpkg_lock_held,
    install: tuple[str, ...] = INSTALL_RELEASES,
    detect_only: tuple[str, ...] = DETECT_ONLY_RELEASES,
) -> PlatformInfo:
    """Collect every platform fact. ``root`` lets tests point at a fixture tree."""
    env = os.environ if env is None else env
    root = Path(root)
    osr = read_os_release(root)
    try:
        proc_version = (root / "proc" / "version").read_text(encoding="utf-8", errors="replace")
    except OSError:
        proc_version = None
    return PlatformInfo(
        os=osr,
        support=support_for(osr, install, detect_only),
        wsl=is_wsl(proc_version),
        root=geteuid() == 0,
        sudo_user=env.get("SUDO_USER") or None,
        dpkg_locked=lock_probe(root / DPKG_LOCK),
        arch=machine(),
    )


# ------------------------------------------------------------------ Windows
# eSim's Windows installer is x64 only (installer.iss:44-45) and needs Windows 10 or
# newer for its bundled KiCad 9 and Python 3.12 (deps-manifest.json).
WINDOWS_MIN_MAJOR = 10


def _windows_admin() -> bool:  # pragma: no cover - Windows only
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def detect_windows(
    version: Callable[[], str] = _stdlib_platform.version,
    release: Callable[[], str] = _stdlib_platform.release,
    machine: Callable[[], str] = _stdlib_platform.machine,
    is_admin: Callable[[], bool] = _windows_admin,
) -> PlatformInfo:
    """Platform facts on Windows; every input injectable so tests run on Linux."""
    ver = version()  # e.g. "10.0.26200"
    build = ver.split(".")[2] if ver.count(".") >= 2 else ""
    name = "Windows 11" if build.isdigit() and int(build) >= 22000 else f"Windows {release()}"
    osr = OsRelease(id="windows", version_id=ver, pretty_name=f"{name} (build {build or '?'})")
    try:
        major = int(ver.split(".")[0])
    except ValueError:
        major = 0
    arch = machine()
    support = Support.INSTALL if major >= WINDOWS_MIN_MAJOR else Support.UNSUPPORTED_PLATFORM
    return PlatformInfo(os=osr, support=support, wsl=False, root=False, sudo_user=None,
                        dpkg_locked=None, arch=arch, windows=True,
                        admin=is_admin())  # fmt: skip
