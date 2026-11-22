"""eSim's toolchain on Windows: find it, probe it, judge it (docs/windows-notes.md, D21).

eSim 2.6 on Windows is one bundled install tree (``%ESIM_HOME%``, by default
C:\\FOSSEE\\eSim): its own Python, its custom ngspice, the official ngspice as a
fallback, KiCad, Icarus and, as an optional "HDL toolchain" component, MSYS2 with
gcc, make, Verilator and GHDL. This module resolves each tool exactly as eSim does
on Windows (src/maker/CosimConfig.py with ``_WIN``, windows/esim.bat), and builds
the same Snapshot the Linux path builds, so status, flows, JSON and the log are
shared. Paths are composed with ``pathlib.PureWindowsPath``; files and commands
go through the host's fs and runner only, so tests run on Linux with fakes.

Flows eSim's own install cannot run (no HDL component; official ngspice without
ivlng/ghdl.cm; Icarus without libvvp) are reported as not available, with the
reason, rather than as broken tools.
"""

from __future__ import annotations

import configparser
from collections.abc import Mapping
from pathlib import PureWindowsPath as WinPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from esimtm.classifier import Evidence, State, ToolState, Verdict, _version_verdicts
from esimtm.esim_locator import EsimInstall, Location, Status
from esimtm.probes import Candidate, Observation

if TYPE_CHECKING:  # pragma: no cover
    from esimtm.cli import Host, Snapshot
    from esimtm.manifest import Manifest

DEFAULT_ROOT = WinPath("C:/FOSSEE/eSim")  # installer.iss:37 ({sd}\FOSSEE\eSim)
APP_ENTRY = ("src", "frontEnd", "Application.py")
DEFAULT_PATHEXT = ".COM;.EXE;.BAT;.CMD"
VERSION_TIMEOUT = 20.0
IMPORTS = ("PyQt6.QtWidgets", "PyQt6.QtSvg", "PyQt6.Qsci")  # build-windows.ps1:246
PIP_IMPORTS = ("hdlparse",)  # src/maker/ModelGeneration.py:51


def win(*parts: str | WinPath) -> str:
    return str(WinPath(*parts))


# ------------------------------------------------------------------ the tree
def user_home(env: Mapping[str, str]) -> str:
    """os.path.expanduser("~") on Windows: USERPROFILE, else HOMEDRIVE+HOMEPATH."""
    return env.get("USERPROFILE") or (env.get("HOMEDRIVE", "C:") + env.get("HOMEPATH", "\\"))


def read_ini(fs, path: str) -> configparser.ConfigParser | None:
    text = fs.read_text(path)
    if text is None:
        return None
    parser = configparser.ConfigParser()
    try:
        parser.read_string(text, source=path)
    except configparser.Error:
        return None
    return parser


def _get(parser, section: str, key: str) -> str | None:
    if parser is None:
        return None
    try:
        return parser.get(section, key) or None
    except (configparser.Error, KeyError):
        return None


def is_tree(fs, root: str | None) -> bool:
    return bool(root) and fs.is_file(win(root, *APP_ENTRY))


def locate(fs, env: Mapping[str, str], hint: str | None = None) -> Location:
    """The eSim tree: --esim-home, %ESIM_HOME%, ~/.esim/config.ini eSim_HOME, then the
    installer's default folder (installer.iss:37). The launcher sets ESIM_HOME to its
    own folder (esim.bat:10-12), so a tree that has esim.bat is the one eSim runs."""
    home = user_home(env)
    esim_cfg = read_ini(fs, win(home, ".esim", "config.ini"))
    config_home = _get(esim_cfg, "eSim", "eSim_HOME")
    for cand in (hint, env.get("ESIM_HOME"), config_home, str(DEFAULT_ROOT)):
        if is_tree(fs, cand):
            version = fs.read_text(win(cand, "VERSION"))
            launcher = win(cand, "esim.bat")
            inst = EsimInstall(
                "native",
                str(WinPath(cand)),
                (version or "").strip() or None,
                launcher if fs.is_file(launcher) else None,
                win(cand, "python", "python.exe"),
            )
            return Location(Status.FOUND, inst, (inst,), config_home, None, (), home)
    return Location(Status.NO_ESIM, None, (), config_home, None, (), home)


def which(fs, env: Mapping[str, str], name: str) -> list[str]:
    """Every match for ``name`` on PATH, PATHEXT applied, in PATH order (shutil.which)."""
    exts = [e.lower() for e in (env.get("PATHEXT") or DEFAULT_PATHEXT).split(";") if e]
    names = [name] if WinPath(name).suffix.lower() in exts else [name + e for e in exts]
    out = []
    for d in (env.get("PATH") or env.get("Path") or "").split(";"):
        if not d.strip():
            continue
        for n in names:
            p = win(d.strip().strip('"'), n)
            if fs.is_file(p) and p not in out:
                out.append(p)
    return out


# ------------------------------------------------------------------ probes
class _Ctx:
    def __init__(self, host: Host, loc: Location):
        self.fs, self.runner, self.env = host.fs, host.runner, host.env
        self.loc = loc
        self.root = loc.active.home if loc.active else None
        self.nghdl_cfg = read_ini(self.fs, win(loc.home_dir, ".nghdl", "config.ini"))

    def cfg(self, section: str, key: str) -> str | None:
        return _get(self.nghdl_cfg, section, key)

    def cand(self, path: str | None, source: str) -> Candidate | None:
        if not path:
            return None
        return Candidate(str(WinPath(path)), source, self.fs.is_file(path), str(WinPath(path)))

    def version(self, argv: list[str]):
        return self.runner.run(argv, timeout=VERSION_TIMEOUT)


def _obs(tool: str, tried: list[Candidate | None], hits: list[str], version, facts) -> Observation:
    tried_c = tuple(c for c in tried if c is not None)
    chosen = next((c for c in tried_c if c.exists), None)
    return Observation(
        tool,
        chosen.path if chosen else None,
        chosen.source if chosen else None,
        chosen.realpath if chosen else None,
        None,  # Windows: no package manager owns these files
        tried_c,
        tuple(Candidate(h, "path", True, h) for h in hits),
        version,
        MappingProxyType(facts),
    )


def probe_ngspice(c: _Ctx) -> Observation:
    """$ESIM_NGSPICE, <NGHDL_HOME>\\install_dir\\bin\\ngspice.exe, then PATH, where the
    launcher puts the official build (tools\\ngspice\\bin) (CC:89-99, esim.bat:16-25)."""
    nghdl_home = c.cfg("NGHDL", "NGHDL_HOME") or (win(c.root, "tools", "nghdl") if c.root else None)
    tried = [c.cand(c.env.get("ESIM_NGSPICE"), "env:ESIM_NGSPICE")]
    if nghdl_home:
        tried.append(
            c.cand(win(nghdl_home, "install_dir", "bin", "ngspice.exe"), "nghdl:NGHDL_HOME")
        )
    if c.root:
        tried.append(c.cand(win(c.root, "tools", "ngspice", "bin", "ngspice.exe"), "bundled"))
    hits = which(c.fs, c.env, "ngspice")
    tried += [c.cand(h, "path") for h in hits]
    obs = _obs("ngspice-nghdl", tried, hits, None, {})
    facts: dict[str, Any] = {"nghdl_home": nghdl_home, "code_models": (), "damaged": ()}
    version = None
    if obs.binary:
        prefix = WinPath(obs.binary).parent.parent
        cm_dir = win(prefix, "lib", "ngspice")
        models = c.fs.listdir(cm_dir)
        facts["code_model_dir"] = cm_dir if models is not None else None
        # ivlng.dll is the d_cosim adapter on Windows (esim.bat:18-22)
        facts["code_models"] = tuple(models or ())
        facts["custom_build"] = bool(nghdl_home) and obs.source in ("nghdl:NGHDL_HOME",)
        console = win(WinPath(obs.binary).parent, "ngspice_con.exe")  # the official build's
        exe = console if c.fs.is_file(console) else obs.binary  # console twin (ngspice.exe = GUI)
        version = c.version([exe, "--version"])
        facts["console"] = exe  # what batch runs use: the official ngspice.exe is the GUI build
    return Observation(
        obs.tool,
        obs.binary,
        obs.source,
        obs.realpath,
        None,
        obs.tried,
        obs.path_hits,
        version,
        MappingProxyType(facts),
    )


def _kicad_dirs(c: _Ctx) -> list[str]:
    out = []
    pf = c.env.get("ProgramFiles") or "C:\\Program Files"
    for d in sorted(c.fs.listdir(win(pf, "KiCad")) or (), reverse=True):
        out.append(win(pf, "KiCad", d, "bin"))
    return out


def probe_kicad(c: _Ctx) -> Observation:
    """The bundled KiCad wins, a system-wide one is the fallback (esim.bat:28-31)."""
    tried: list[Candidate | None] = []
    if c.root:
        tried.append(c.cand(win(c.root, "tools", "kicad", "bin", "kicad-cli.exe"), "bundled"))
    tried += [c.cand(win(d, "kicad-cli.exe"), "system") for d in _kicad_dirs(c)]
    hits = which(c.fs, c.env, "kicad-cli")
    tried += [c.cand(h, "path") for h in hits]
    obs = _obs("kicad", tried, hits, None, {})
    version = c.version([obs.binary, "version"]) if obs.binary else None
    return Observation(
        obs.tool,
        obs.binary,
        obs.source,
        obs.realpath,
        None,
        obs.tried,
        obs.path_hits,
        version,
        MappingProxyType({}),
    )


def _libvvp_dir(c: _Ctx, iverilog: str | None) -> str | None:
    cfg = c.cfg("COSIM", "IVERILOG_LIB")
    dirs = [cfg] if cfg and c.fs.is_dir(cfg) else []
    if iverilog:
        prefix = WinPath(iverilog).parent.parent
        dirs += [win(prefix, "bin"), win(prefix, "lib")]  # mingw puts DLLs in bin\ (CC:329)
    for d in dirs:
        names = c.fs.listdir(d) or ()
        if any(n.lower().startswith("libvvp") or n.lower() == "vvp.dll" for n in names):
            return d
    return None


def probe_iverilog(c: _Ctx) -> Observation:
    """$ESIM_IVERILOG, [COSIM] IVERILOG, the bundled library\\bin\\iverilog, PATH, then the
    standard install folders (CC:220-258)."""
    tried = [
        c.cand(c.env.get("ESIM_IVERILOG"), "env:ESIM_IVERILOG"),
        c.cand(c.cfg("COSIM", "IVERILOG"), "cosim:IVERILOG"),
    ]
    if c.root:
        tried.append(
            c.cand(win(c.root, "library", "bin", "iverilog", "bin", "iverilog.exe"), "bundled")
        )
    hits = which(c.fs, c.env, "iverilog")
    tried += [c.cand(h, "path") for h in hits]
    for d in (
        "C:\\Program Files\\iverilog\\bin",
        "C:\\Program Files (x86)\\iverilog\\bin",
        "C:\\iverilog\\bin",
    ):
        tried.append(c.cand(win(d, "iverilog.exe"), "system"))
    obs = _obs("iverilog", tried, hits, None, {})
    facts: dict[str, Any] = {"libvvp": False, "libdir": None, "vvp": None}
    version = None
    if obs.binary:
        vvp = win(WinPath(obs.binary).parent, "vvp.exe")
        facts["vvp"] = Candidate(vvp, "next to iverilog", c.fs.is_file(vvp), vvp)
        libdir = _libvvp_dir(c, obs.binary)
        facts["libdir"], facts["libvvp"] = libdir, bool(libdir)
        version = c.version([obs.binary, "-V"])
    return Observation(
        obs.tool,
        obs.binary,
        obs.source,
        obs.realpath,
        None,
        obs.tried,
        obs.path_hits,
        version,
        MappingProxyType(facts),
    )


def probe_python(c: _Ctx) -> Observation:
    """eSim's private Python (<root>\\python\\python.exe, esim.bat:42) and its imports."""
    py = win(c.root, "python", "python.exe") if c.root else None
    obs = _obs("python-pyqt6", [c.cand(py, "bundled")], [], None, {})
    imports: dict[str, Any] = {}
    version = None
    if obs.binary:
        version = c.version([obs.binary, "--version"])
        for module in (*IMPORTS, *PIP_IMPORTS):
            imports[module] = c.runner.run(
                [obs.binary, "-c", f"import {module}"], timeout=VERSION_TIMEOUT
            )
    return Observation(
        obs.tool,
        obs.binary,
        obs.source,
        obs.realpath,
        None,
        obs.tried,
        obs.path_hits,
        version,
        MappingProxyType({"imports": MappingProxyType(imports)}),
    )


# name -> (executables under <MSYS_HOME>\mingw64\bin, the version argument)
MSYS_TOOLS = {
    "gcc": (("gcc.exe",), "--version"),
    "make": (("mingw32-make.exe", "make.exe"), "--version"),
    "verilator": (("verilator_bin.exe", "verilator.exe"), "--version"),  # TC:249-253
    "ghdl": (("ghdl.exe",), "--version"),
}


def probe_msys(c: _Ctx, name: str) -> Observation:
    """<MSYS_HOME>\\mingw64\\bin\\<tool>.exe first, then PATH (TC:118-150). MSYS_HOME is
    [COMPILER] MSYS_HOME, else <root>\\tools\\msys64 (the HDL component, IS:213)."""
    msys = c.cfg("COMPILER", "MSYS_HOME") or (win(c.root, "tools", "msys64") if c.root else None)
    exes, arg = MSYS_TOOLS[name]
    tried = [c.cand(win(msys, "mingw64", "bin", e), "msys:MSYS_HOME") for e in exes] if msys else []
    hits = [h for e in exes for h in which(c.fs, c.env, WinPath(e).stem)]
    tried += [c.cand(h, "path") for h in hits]
    obs = _obs(
        name,
        tried,
        hits,
        None,
        {"msys_home": msys, "msys_home_exists": bool(msys) and c.fs.is_dir(msys)},
    )
    version = c.version([obs.binary, arg]) if obs.binary else None
    return Observation(
        obs.tool,
        obs.binary,
        obs.source,
        obs.realpath,
        None,
        obs.tried,
        obs.path_hits,
        version,
        obs.facts,
    )


def probe_all(manifest: Manifest, host: Host, loc: Location) -> dict[str, Observation]:
    c = _Ctx(host, loc)
    out = {
        "ngspice-nghdl": probe_ngspice(c),
        "kicad": probe_kicad(c),
        "iverilog": probe_iverilog(c),
        "python-pyqt6": probe_python(c),
    }
    for name in MSYS_TOOLS:
        out[name] = probe_msys(c, name)
    return {name: out[name] for name in manifest.tools if name in out}


# ------------------------------------------------------------------ classify
_SOURCE_TEXT = {
    "nghdl:NGHDL_HOME": "eSim's custom ngspice ([NGHDL] NGHDL_HOME)",
    "bundled": "bundled with eSim",
    "system": "a system-wide install",
    "path": "found on PATH",
    "msys:MSYS_HOME": "eSim's HDL toolchain (MSYS2)",
    "cosim:IVERILOG": "eSim's Icarus ([COSIM] IVERILOG)",
}


def classify(manifest: Manifest, observations: Mapping[str, Observation]) -> dict[str, ToolState]:
    """One state per tool, with the version rules of the shared manifest (min, tested max)."""
    from dataclasses import replace

    from esimtm import versions, windows_install

    regex = windows_install.load().get("version_regex", {})  # Windows output (the manifest)
    states = {}
    for name, obs in observations.items():
        tool = manifest.tools[name]
        if name in regex:
            tool = replace(tool, version_regex=regex[name])
        if not obs.present:
            where = ", ".join(c.path for c in obs.tried) or "PATH"
            states[name] = ToolState(
                name, State.MISSING, f"{name} not found (looked at: {where})", Evidence()
            )
            continue
        text = obs.version.output if obs.version is not None else ""
        version = versions.parse_version(text, tool.version_regex) if text else versions.UNKNOWN
        ev = Evidence(
            obs.binary,
            obs.realpath,
            None if version is versions.UNKNOWN else str(version),
            None,
            _SOURCE_TEXT.get(obs.source or "", obs.source),
        )
        verdicts: list[Verdict] = []
        if name == "python-pyqt6":
            failed = [m for m, r in obs.facts.get("imports", {}).items() if not r.ok]
            if failed:
                verdicts.append(
                    Verdict(
                        State.BROKEN,
                        f"eSim's Python ({obs.binary}) cannot import {', '.join(failed)}",
                    )
                )
        elif version is versions.UNKNOWN:
            verdicts.append(
                Verdict(State.UNKNOWN_VERSION, f"{obs.binary} runs, but its version cannot be read")
            )
        else:
            verdicts += _version_verdicts(tool, str(version), None)
        order = list(State)
        verdicts.sort(key=lambda v: order.index(v.state))
        if verdicts:
            top, *rest = verdicts
            states[name] = ToolState(name, top.state, top.reason, ev, tuple(rest))
        else:
            states[name] = ToolState(
                name, State.OK, _SOURCE_TEXT.get(obs.source or "", "found"), ev
            )
    return states


def unavailable(observations: Mapping[str, Observation]) -> dict[str, str]:
    """Flows this eSim install cannot run by its own design (docs/windows-notes.md), with why.
    Only for installed tools: a missing tool is a problem, reported as such."""
    out: dict[str, str] = {}
    ng = observations.get("ngspice-nghdl")
    if ng is not None and ng.present:
        models = [m.lower() for m in ng.facts.get("code_models", ())]
        if not ng.facts.get("custom_build"):
            # by provenance, not by file names: only eSim's custom build (tools\\nghdl) is
            # meant to carry d_cosim's ivlng and ghdl.cm (build-windows.ps1:28-33)
            out["dcosim"] = out["nghdl"] = (
                "this is the official ngspice (tools\\ngspice), eSim's plain-simulation"
                " fallback; d_cosim and NGHDL need eSim's custom build from eSim's installer"
                " (build-windows.ps1:291-312)"
            )
        else:
            if not any(m.startswith("ivlng") for m in models):
                out["dcosim"] = "eSim's custom ngspice has no ivlng (an incomplete build)"
            if "ghdl.cm" not in models:
                out["nghdl"] = "eSim's custom ngspice has no ghdl.cm (an incomplete build)"
    iv = observations.get("iverilog")
    if iv is not None and iv.present and not iv.facts.get("libvvp"):
        out.setdefault(
            "dcosim",
            "this Icarus has no libvvp (the Bleyer fallback, deps-manifest"
            " iverilog.notes): the Verilog Verifier works, d_cosim does not",
        )
    hdl = [observations.get(t) for t in ("make", "gcc")]
    if all(o is not None and not o.present and not o.facts.get("msys_home_exists") for o in hdl):
        why = "eSim's optional HDL-toolchain component (MSYS2) is not installed (installer.iss:77)"
        out.setdefault("ngveri", why)
        out.setdefault("nghdl", why)
    return out


def take_snapshot(manifest: Manifest, host: Host, hint: str | None = None) -> Snapshot:
    from esimtm.cli import Snapshot

    loc = locate(host.fs, host.env, hint)
    observations = probe_all(manifest, host, loc)
    states = classify(manifest, observations)
    snap = Snapshot(manifest, host.platform, loc, states, None, observations=observations)
    snap.unavailable = unavailable(observations)
    if not loc.active:
        snap.notes.append(
            "no eSim install found (looked at --esim-home, %ESIM_HOME%,"
            " ~/.esim/config.ini eSim_HOME and C:\\FOSSEE\\eSim)"
        )
    return snap


HDL_TOOLS = ("gcc", "make", "verilator", "ghdl")


def next_step(state: ToolState) -> str:
    """What to do about a tool on Windows: eSim's own Windows layout, never apt."""
    if state.tool in HDL_TOOLS:
        return (
            "Install eSim's HDL-toolchain (MSYS2) component with eSim's Windows installer;"
            " it provides gcc, make, Verilator and GHDL."
        )
    if state.state is State.MISSING:
        return (
            "Run `esimtm install --profile full` (it stages eSim's own pinned file), or"
            " install eSim with its Windows installer."
        )
    if state.state is State.BROKEN:
        return (
            "Reinstall it: `esimtm install --profile full` stages eSim's pinned file again,"
            " or repair eSim with its Windows installer."
        )
    if state.state in (State.OUTDATED, State.UNKNOWN_VERSION):
        return "Run `esimtm check-updates`, then `esimtm install`, which stages eSim's pin."
    if state.state is State.TOO_NEW:
        return "Newer than eSim 2.6 was tested with; it usually works (a warning only)."
    return state.reason
