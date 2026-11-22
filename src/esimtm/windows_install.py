"""Windows install backend ``download`` (D21): eSim's own pinned files, staged as eSim stages them.

For each tool a profile needs that is not OK, take its entry in eSim's
deps-manifest.json (manifests/esim-2.6-windows-deps.json, an unchanged copy).
Then:
  1. download it over HTTPS into a cache (%LOCALAPPDATA%\\esimtm\\downloads);
  2. verify its SHA-256 against the manifest and refuse on a mismatch (as
     build-windows.ps1 does);
  3. extract it into a staging folder next to the target, the way the build
     script does (7z, 7z -tNsis with eSim's prune list, the Inno {app} payload,
     or the nupkg's tools\\ folder);
  4. check that the expected executable is there, then swap the staged folder
     in (an existing broken target is moved aside first and restored if the
     swap fails). A failure leaves the target as it was.

Nothing is run from the downloads. Python's pip step is the exception: it runs
the staged python.exe on eSim's requirements-windows.txt, as the build does.
Writing into an eSim tree under C:\\FOSSEE needs admin (installer.iss:47). Without
write access install refuses (exit 4) and says so. All commands go through the
runner; downloads use urllib.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import tomllib
import urllib.request
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from pathlib import PureWindowsPath as WinPath
from typing import TYPE_CHECKING

from esimtm.planner import Action, Kind, Plan

if TYPE_CHECKING:  # pragma: no cover
    from esimtm.cli import Host, Snapshot
    from esimtm.manifest import Manifest

MANIFEST_DIR = Path(__file__).resolve().parent.parent.parent / "manifests"
WINDOWS_MANIFEST = MANIFEST_DIR / "esim-2.6-windows.toml"
CHUNK = 1 << 20
DOWNLOAD_TIMEOUT = 120.0
EXTRACT_TIMEOUT = 1800.0
RETRIES = 3  # per URL, for 5xx answers and network errors; 4xx is not retried
REPO = "https://github.com/Probot-01/esim-toolchain-manager"


def user_agent() -> str:
    """An honest User-Agent. downloads.kicad.org answers 403 to Python's default
    ("Python-urllib/3.x"); eSim's own build sends one too ("eSim-build", BW:130)."""
    from esimtm import __version__

    return f"esimtm/{__version__} (+{REPO})"


@dataclass(frozen=True)
class Dep:
    name: str
    version: str
    url: str
    filename: str
    sha256: str
    mirrors: tuple[str, ...] = ()  # other places serving the same file (same SHA-256)


def load(path: Path = WINDOWS_MANIFEST) -> dict:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    deps = json.loads((path.parent / data["deps"]).read_text(encoding="utf-8"))
    mirrors = data.get("mirrors", {})
    data["_deps"] = {
        k: Dep(
            k,
            v.get("version", ""),
            v["url"],
            v["filename"],
            v.get("sha256", ""),
            tuple(mirrors.get(k, ())),
        )
        for k, v in deps.items()
        if not k.startswith("_")
    }
    return data


class InstallError(Exception):
    pass


# ------------------------------------------------------------------ plan
def make_plan(
    manifest: Manifest, snap: Snapshot, profile: str, root: str | None, win: dict | None = None
) -> Plan:
    win = win or load()
    if profile not in manifest.profiles:
        raise KeyError(f"unknown profile {profile!r} (known: {', '.join(manifest.profiles)})")
    required = manifest.profiles[profile]
    actions, held = [], []
    for name in required:
        state = snap.states[name]
        if state.state.healthy:
            continue
        recipe = win.get("install", {}).get(name)
        if recipe is None:
            held.append(
                Action(
                    Kind.MANUAL,
                    (name,),
                    "manual",
                    f"{state.state.name}: {win.get('manual', {}).get(name, state.reason)}",
                )
            )
            continue
        if not root:
            held.append(
                Action(
                    Kind.MANUAL,
                    (name,),
                    "manual",
                    f"{state.state.name}: no eSim tree found to install into; pass"
                    " --esim-home <eSim tree> (an installed eSim is found by itself)",
                )
            )
            continue
        dep = win["_deps"][recipe["dep"]]
        target = str(WinPath(root, recipe["target"]))
        kind = Kind.INSTALL if state.state.name == "MISSING" else Kind.REINSTALL
        steps = (
            ("download", dep.url),
            ("verify sha256", dep.sha256),
            (f"extract ({recipe['method']}) to", target),
        )
        if recipe.get("pip"):
            steps += (
                (
                    str(WinPath(target, "python.exe")),
                    "-m",
                    "pip",
                    "install",
                    "-r",
                    str(WinPath(root, win["requirements"])),
                ),
            )
        reason = state.reason + (f". Note: {recipe['note']}" if recipe.get("note") else "")
        actions.append(
            Action(
                kind,
                (name,),
                "download",
                reason,
                commands=steps,
                cwd=target,
                needs_network=True,
                download=f"{dep.filename} ({dep.name} {dep.version})",
            )
        )
    return Plan(profile, "windows", tuple(required), tuple(actions), tuple(held))


def refusal(plan: Plan, host: Host) -> str | None:
    """Why this plan may not run here: no write access to the eSim tree (admin)."""
    for a in plan.actions:
        parent = Path(a.cwd).parent
        while not parent.exists() and parent != parent.parent:
            parent = parent.parent
        if not os.access(parent, os.W_OK):
            return (
                f"cannot write to {parent}: eSim's tree under C:\\FOSSEE is admin-only"
                " (installer.iss:47). Rerun from an administrator prompt, or use a tree"
                " you own with --esim-home."
            )
    return None


# ------------------------------------------------------------------ execute
def cache_dir(env: Mapping[str, str]) -> Path:
    base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "esimtm" / "downloads"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, part: Path, opener, sleep) -> None:
    """One URL into ``part``: an honest User-Agent, redirects followed (urllib does),
    5xx and network errors retried with backoff; a 4xx raises at once."""
    import urllib.error

    last: Exception | None = None
    for attempt in range(RETRIES):
        # the local file first: a write-side error is not a network error and is not retried
        try:
            fh = part.open("wb")
        except OSError as exc:
            raise InstallError(f"cannot write {part}: {exc.strerror or exc}") from None
        req = urllib.request.Request(url, headers={"User-Agent": user_agent()})
        try:
            with fh, opener(req, timeout=DOWNLOAD_TIMEOUT) as resp:
                shutil.copyfileobj(resp, fh, CHUNK)
            return
        except urllib.error.HTTPError as exc:
            if exc.code < 500:
                raise InstallError(f"HTTP {exc.code} {exc.reason} from {url}") from None
            last = exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
        if attempt + 1 < RETRIES:
            sleep(2**attempt)
    raise InstallError(f"{url} failed {RETRIES} times; last error: {last}")


def fetch(
    dep: Dep,
    cache: Path,
    emit: Callable[[str], None],
    opener: Callable = urllib.request.urlopen,
    sleep: Callable[[float], None] = time.sleep,
) -> Path:
    """The verified file: from the cache if its hash matches, else downloaded over HTTPS
    from eSim's URL, then from each mirror. A file is kept only if its SHA-256 is eSim's
    pinned one, whichever URL served it."""
    if not dep.url.lower().startswith("https://"):
        raise InstallError(f"{dep.name}: refusing a non-HTTPS URL {dep.url}")
    if not dep.sha256:
        raise InstallError(f"{dep.name}: the manifest has no sha256; refusing an unverified file")
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / dep.filename
    if path.is_file() and sha256_file(path) == dep.sha256:
        emit(f"{dep.filename}: already downloaded, sha256 matches")
        return path
    part = path.with_name(path.name + ".part")
    failures = []
    for url in (dep.url, *dep.mirrors):
        if not url.lower().startswith("https://"):
            failures.append(f"refusing a non-HTTPS URL {url}")
            continue
        emit(f"downloading {url}")
        try:
            _download(url, part, opener, sleep)
        except InstallError as exc:
            part.unlink(missing_ok=True)
            failures.append(str(exc))
            continue
        got = sha256_file(part)
        if got != dep.sha256:
            part.unlink(missing_ok=True)
            failures.append(f"{url} served a file with sha256 {got}, not eSim's {dep.sha256}")
            continue
        os.replace(part, path)
        emit(f"{dep.filename}: sha256 verified")
        return path
    raise InstallError(
        f"could not download {dep.filename} ({dep.name} {dep.version}): "
        + "; ".join(failures)
        + f". Try again later, or put the file in {cache} (it is used if its sha256 matches)."
    )


def seven_zip(host: Host) -> str:
    from esimtm.windows import which

    hits = which(host.fs, host.env, "7z")
    pf = Path(host.env.get("ProgramFiles") or "C:\\Program Files") / "7-Zip" / "7z.exe"
    for cand in (*hits, str(pf)):
        if host.fs.is_file(cand):
            return cand
    raise InstallError("7-Zip is needed to unpack eSim's pinned archives (build-windows.ps1:93-98)")


def _single_root(d: Path) -> Path:
    items = [p for p in d.iterdir()]
    return items[0] if len(items) == 1 and items[0].is_dir() else d


def extract(method: str, archive: Path, stage: Path, recipe: dict, host: Host) -> None:
    raw = stage.with_name(stage.name + "-raw")
    raw.mkdir(parents=True)
    try:
        if method == "nupkg":
            with zipfile.ZipFile(archive) as z:
                z.extractall(raw)
            shutil.move(str(raw / "tools"), str(stage))
            return
        sz = seven_zip(host)
        if method == "nsis":
            argv = [
                sz,
                "x",
                "-tNsis",
                str(archive),
                f"-o{stage}",
                "-y",
                *(f"-x!{p}" for p in recipe.get("prune", ())),
            ]
            res = host.runner.run(argv, timeout=EXTRACT_TIMEOUT)
            if res.rc >= 2:  # rc 1: warnings only (NSIS signature tail), BW:924-927
                raise InstallError(f"7z failed (rc {res.rc}): {res.output[-300:]}")
            return
        res = host.runner.run([sz, "x", str(archive), f"-o{raw}", "-y"], timeout=EXTRACT_TIMEOUT)
        if res.rc >= 2:
            raise InstallError(f"7z failed (rc {res.rc}): {res.output[-300:]}")
        payload = (
            raw / "{app}" if method == "inno" and (raw / "{app}").is_dir() else _single_root(raw)
        )
        shutil.move(str(payload), str(stage))
    finally:
        shutil.rmtree(raw, ignore_errors=True)


def execute(
    action: Action, host: Host, emit: Callable[[str], None], win: dict | None = None
) -> None:
    """Download, verify, extract into a staging folder, check, swap in. Raises InstallError,
    with the target left as it was."""
    win = win or load()
    name = action.tools[0]
    recipe = win["install"][name]
    dep = win["_deps"][recipe["dep"]]
    target = Path(action.cwd)
    archive = fetch(dep, cache_dir(host.env), emit)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
    stage = target.with_name(f".{target.name}.esimtm-stage-{stamp}")
    old = target.with_name(f".{target.name}.esimtm-old-{stamp}")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        extract(recipe["method"], archive, stage, recipe, host)
        if recipe.get("version_file"):
            (stage / recipe["version_file"]).write_text(dep.version)
        if not (stage / WinPath(recipe["check"])).is_file():
            raise InstallError(f"{recipe['check']} is not in the extracted {dep.filename}")
        if target.exists():
            os.replace(target, old)
        try:
            os.replace(stage, target)
        except OSError:
            if old.exists():
                os.replace(old, target)
            raise
    except (OSError, InstallError) as exc:
        shutil.rmtree(stage, ignore_errors=True)
        raise InstallError(str(exc)) from None
    shutil.rmtree(old, ignore_errors=True)
    emit(f"staged {dep.name} {dep.version} in {target}")
    if recipe.get("pip"):
        reqs = Path(target).parent / WinPath(win["requirements"])
        py = target / "python.exe"
        for argv in (
            [str(py), "-m", "pip", "install", "--upgrade", "pip", "--quiet"],
            [str(py), "-m", "pip", "install", "--quiet", "-r", str(reqs)],
        ):
            res = host.runner.run(argv, timeout=EXTRACT_TIMEOUT)
            if not res.ok:
                raise InstallError(f"pip failed (rc {res.rc}): {res.output[-300:]}")
        emit("installed eSim's Python packages (requirements-windows.txt)")
