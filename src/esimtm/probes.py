"""Observe each tool in the manifest: which binary eSim would use, and what it says.

A probe only gathers facts. It never decides whether a tool is good: that is
the classifier's job (``esimtm.classifier``), and so is every version
comparison. Here we:

* resolve the binary in eSim's own order (``src/maker/CosimConfig.py``):
    ngspice   $ESIM_NGSPICE -> <NGHDL_HOME>/install_dir/bin/ngspice -> PATH   (CC:88-99)
    iverilog  $ESIM_IVERILOG -> [COSIM] IVERILOG -> <tree>/library/bin/iverilog/bin -> PATH
                                                                           (CC:246-264)
    vvp       $ESIM_VVP -> [COSIM] VVP -> next to iverilog -> bundled -> PATH (CC:267-285)
    the rest  PATH, like ToolchainCheck._find_tool (TC:132-146)
* list every PATH hit (like ``which -a``) with its real path and owning package
  (``dpkg -S`` on the real path), so shadowing can be seen;
* run the manifest's version command and keep the whole output (all lines,
  not just the first: doctor gap G1);
* collect tool-specific facts: the GHDL backend and a compile smoke test,
  ngspice provenance and code models, libvvp for Icarus, and the eSim venv's
  PyQt6 imports.

Every command goes through the runner; every file question through the
filesystem object. Tests pass a FakeRunner and a FakeFS.
"""

from __future__ import annotations

import os
import posixpath
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from esimtm.esim_locator import Location, ini_get, read_ini
from esimtm.hostfs import FakeFS, HostFS, elf_intact
from esimtm.manifest import Manifest, Tool
from esimtm.runner import FakeRunner, Result, Runner

DEFAULT_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
DEFAULT_NGHDL_DIR = "nghdl-simulator"  # nghdl/install-nghdl.sh installs to ~/nghdl-simulator
SMOKE_VHDL = "entity t is end t;\narchitecture a of t is begin end a;\n"  # IN:204-213
IMPORT_TIMEOUT = 30.0
SMOKE_TIMEOUT = 60.0

FS = HostFS | FakeFS
RUNNER = Runner | FakeRunner


@dataclass(frozen=True)
class Candidate:
    """One place a binary was looked for."""

    path: str
    source: str  # "env:ESIM_NGSPICE", "nghdl:NGHDL_HOME", "cosim:IVERILOG", "bundled", "path"
    exists: bool
    realpath: str | None = None
    package: str | None = None  # dpkg owner of the real path, None if unowned or unknown


@dataclass(frozen=True)
class Observation:
    tool: str
    binary: str | None  # the one eSim would run, or None
    source: str | None
    realpath: str | None
    package: str | None
    tried: tuple[Candidate, ...]  # eSim's resolution order, in order
    path_hits: tuple[Candidate, ...]  # every executable of that name on PATH, in PATH order
    version: Result | None  # the version command's result (whole output)
    facts: Mapping[str, Any] = field(default_factory=dict)

    @property
    def present(self) -> bool:
        return self.binary is not None

    @property
    def version_output(self) -> str | None:
        return self.version.output if self.version is not None else None


@dataclass
class Context:
    """What every probe needs: the machine, the environment, and eSim's location."""

    fs: FS
    runner: RUNNER
    env: Mapping[str, str]
    location: Location | None = None
    smoke: bool = True  # run the GHDL compile smoke test
    _owners: dict[str, str | None] = field(default_factory=dict)
    _nghdl_cfg: Any = None
    _nghdl_read: bool = False

    @property
    def home(self) -> str:
        return self.env.get("HOME") or "/root"

    @property
    def path_dirs(self) -> list[str]:
        return [d for d in self.env.get("PATH", DEFAULT_PATH).split(":") if d]

    def nghdl(self, section: str, key: str) -> str | None:
        """A value from ~/.nghdl/config.ini, read once, with eSim's interpolation."""
        if not self._nghdl_read:
            path = posixpath.join(self.home, ".nghdl", "config.ini")
            self._nghdl_cfg = read_ini(self.fs, path)
            self._nghdl_read = True
        return ini_get(self._nghdl_cfg, section, key)

    def owner(self, realpath: str | None) -> str | None:
        """The dpkg package owning ``realpath`` (``dpkg -S``), cached. None if none or no dpkg."""
        if not realpath:
            return None
        if realpath not in self._owners:
            self._owners[realpath] = parse_dpkg_s(self.runner.run(["dpkg", "-S", realpath]))
        return self._owners[realpath]

    def candidate(
        self, path: str, source: str, executable: bool = True, owner: bool = True
    ) -> Candidate:
        ok = self.fs.is_executable(path) if executable else self.fs.is_file(path)
        if not ok:
            return Candidate(path, source, False)
        real = self.fs.realpath(path)
        return Candidate(path, source, True, real, self.owner(real) if owner else None)

    def which_all(self, name: str) -> tuple[Candidate, ...]:
        """Every executable called ``name`` on PATH, in order, like ``which -a``."""
        hits = []
        for d in self.path_dirs:
            path = posixpath.join(d, name)
            if self.fs.is_executable(path):
                hits.append(self.candidate(path, "path"))
        return tuple(hits)


def parse_dpkg_s(result: Result) -> str | None:
    """``dpkg -S /usr/bin/ghdl`` -> "ghdl-common". Several owners -> "a, b". None if not owned."""
    if not result.ok:
        return None
    for line in result.stdout.splitlines():
        if line.startswith(("diversion by", "local diversion")):
            continue
        pkgs, sep, _ = line.partition(": ")
        if sep and pkgs.strip():
            return pkgs.strip()
    return None


def _first(tried: list[Candidate]) -> Candidate | None:
    return next((c for c in tried if c.exists), None)


def _observation(
    tool: Tool,
    tried: list[Candidate],
    path_hits: tuple[Candidate, ...],
    version: Result | None,
    facts: dict[str, Any],
) -> Observation:
    chosen = _first(tried)
    return Observation(
        tool=tool.name,
        binary=chosen.path if chosen else None,
        source=chosen.source if chosen else None,
        realpath=chosen.realpath if chosen else None,
        package=chosen.package if chosen else None,
        tried=tuple(tried),
        path_hits=path_hits,
        version=version,
        facts=MappingProxyType(facts),
    )


def _run_version(ctx: Context, tool: Tool, binary: str | None, key: str = "version_cmd"):
    cmd = tool.get(key)
    if not binary or not cmd:
        return None
    return ctx.runner.run([binary, *cmd[1:]])


def _env_file(ctx: Context, var: str) -> list[Candidate]:
    value = ctx.env.get(var)
    return [ctx.candidate(value, f"env:{var}", executable=False)] if value else []


def _path_first(ctx: Context, name: str) -> tuple[list[Candidate], tuple[Candidate, ...]]:
    hits = ctx.which_all(name)
    tried = [hits[0]] if hits else [Candidate(name, "path", False)]
    return tried, hits


# --------------------------------------------------------------------------- tools


def probe_simple(ctx: Context, tool: Tool) -> Observation:
    """A tool found on PATH (verilator, make, gcc), version from the manifest command."""
    tried, hits = _path_first(ctx, tool.binaries[0])
    chosen = _first(tried)
    version = _run_version(ctx, tool, chosen.path if chosen else None)
    return _observation(tool, tried, hits, version, {})


def probe_ghdl(ctx: Context, tool: Tool) -> Observation:
    tried, hits = _path_first(ctx, "ghdl")
    chosen = _first(tried)
    facts: dict[str, Any] = {"backend": None, "smoke": None}
    version = _run_version(ctx, tool, chosen.path if chosen else None)
    if version is not None:
        m = re.search(tool.get("backend_regex"), version.output, re.MULTILINE)
        facts["backend"] = m.group(1).lower() if m else None
    if chosen and ctx.smoke:
        facts["smoke"] = ghdl_smoke(ctx, chosen.path)
    return _observation(tool, tried, hits, version, facts)


def ghdl_smoke(ctx: Context, ghdl: str) -> Result:
    """Analyse and elaborate a one-line entity (nghdl's ghdl_smoke, IN:204-213).

    ``ghdl --version`` can answer while the backend cannot compile (ghdl-llvm
    on 24.04 without libLLVM: doctor gap G3). Returns the failing step's
    result, or the elaboration result when both pass.
    """
    with tempfile.TemporaryDirectory(prefix="esimtm-ghdl-") as tmp:
        with open(os.path.join(tmp, "t.vhdl"), "w", encoding="utf-8") as fh:
            fh.write(SMOKE_VHDL)
        analyse = ctx.runner.run([ghdl, "-a", "t.vhdl"], timeout=SMOKE_TIMEOUT, cwd=tmp)
        if not analyse.ok:
            return analyse
        return ctx.runner.run([ghdl, "-e", "t"], timeout=SMOKE_TIMEOUT, cwd=tmp)


def probe_ngspice(ctx: Context, tool: Tool) -> Observation:
    nghdl_home = ctx.nghdl("NGHDL", "NGHDL_HOME")
    tried = _env_file(ctx, "ESIM_NGSPICE")
    if nghdl_home:
        cand = posixpath.join(nghdl_home, "install_dir", "bin", "ngspice")
        tried.append(ctx.candidate(cand, "nghdl:NGHDL_HOME", executable=False))
    path_tried, hits = _path_first(ctx, "ngspice")
    tried += path_tried
    chosen = _first(tried)
    version = _run_version(ctx, tool, chosen.path if chosen else None)

    default_build = posixpath.join(ctx.home, DEFAULT_NGHDL_DIR, "install_dir", "bin", "ngspice")
    build_home = nghdl_home or (
        posixpath.join(ctx.home, DEFAULT_NGHDL_DIR) if ctx.fs.is_file(default_build) else None
    )
    facts: dict[str, Any] = {
        "nghdl_home": nghdl_home,
        # an NGHDL build on disk, whether or not the config still points at it (G6)
        "nghdl_build": build_home
        if build_home
        and ctx.fs.is_file(posixpath.join(build_home, "install_dir", "bin", "ngspice"))
        else None,
        "provenance": None,
        "code_model_dir": None,
        "code_models": (),
        "damaged": (),
        "apt_code_models": ctx.fs.listdir(tool.get("apt_code_model_dir")) or (),
    }
    if chosen:
        real = chosen.realpath or chosen.path
        prefix = posixpath.dirname(posixpath.dirname(real))
        cm_dir = posixpath.join(prefix, "lib", "ngspice")  # CC:125-129
        models = ctx.fs.listdir(cm_dir)
        facts["code_model_dir"] = cm_dir if models is not None else None
        facts["code_models"] = models or ()
        facts["damaged"] = tuple(
            name
            for name in (models or ())
            if name.endswith((".so", ".cm", ".vpi"))
            and name.startswith(("ivlng", "ghdl"))
            and elf_intact(ctx.fs, posixpath.join(cm_dir, name)) is False
        )
        facts["provenance"] = ngspice_provenance(ctx, tool, real, chosen.package, build_home)
    return _observation(tool, tried, hits, version, facts)


def ngspice_provenance(
    ctx: Context, tool: Tool, real: str, package: str | None, build_home: str | None
) -> str:
    """nghdl (eSim's build), apt (Ubuntu's package) or other. By path, never by version (D11)."""
    if build_home:
        root = ctx.fs.realpath(posixpath.join(build_home, "install_dir")).rstrip("/") + "/"
        if real.startswith(root):
            return "nghdl"
    if package and "ngspice" in package.split(", "):
        return "apt"
    return "other"


def probe_iverilog(ctx: Context, tool: Tool) -> Observation:
    tree = ctx.location.tree if ctx.location else None

    def resolve(name: str, env_var: str, cfg_key: str) -> list[Candidate]:
        tried = _env_file(ctx, env_var)
        cfg = ctx.nghdl("COSIM", cfg_key)
        if cfg:
            tried.append(ctx.candidate(cfg, f"cosim:{cfg_key}", executable=False))
        if tree:
            bundled = posixpath.join(tree, "library", "bin", "iverilog", "bin", name)
            tried.append(ctx.candidate(bundled, "bundled", executable=False))
        return tried

    tried = resolve("iverilog", "ESIM_IVERILOG", "IVERILOG")
    path_tried, hits = _path_first(ctx, "iverilog")
    tried += path_tried
    chosen = _first(tried)

    vvp_tried = _env_file(ctx, "ESIM_VVP")
    cfg_vvp = ctx.nghdl("COSIM", "VVP")
    if cfg_vvp:
        vvp_tried.append(ctx.candidate(cfg_vvp, "cosim:VVP", executable=False))
    if chosen:
        vvp_tried.append(
            ctx.candidate(
                posixpath.join(posixpath.dirname(chosen.path), "vvp"),
                "next-to-iverilog",
                executable=False,
            )
        )
    if tree:
        bundled = posixpath.join(tree, "library", "bin", "iverilog", "bin", "vvp")
        vvp_tried.append(ctx.candidate(bundled, "bundled", executable=False))
    vvp_path_tried, vvp_hits = _path_first(ctx, "vvp")
    vvp_tried += vvp_path_tried
    vvp = _first(vvp_tried)

    libdir = iverilog_libdir(ctx, chosen)
    version = _run_version(ctx, tool, chosen.path if chosen else None)
    vvp_version = None
    if vvp:
        # Like the app at run time (TC:222-224): libvvp is not on the loader path.
        loader = f"LD_LIBRARY_PATH={libdir or ''}"
        vvp_version = ctx.runner.run(["env", loader, vvp.path, *tool.get("vvp_version_cmd")[1:]])
    facts = {
        "vvp": vvp,
        "vvp_tried": tuple(vvp_tried),
        "vvp_path_hits": vvp_hits,
        "vvp_version": vvp_version,
        "libdir": libdir,
        "libvvp": has_libvvp(ctx.fs, libdir),
    }
    return _observation(tool, tried, hits, version, facts)


def has_libvvp(fs: FS, libdir: str | None) -> bool:
    names = fs.listdir(libdir) if libdir else None
    return any(n.startswith("libvvp") for n in names or ())  # CC:341-349


def iverilog_libdir(ctx: Context, iverilog: Candidate | None) -> str | None:
    """CC:314-338: $ESIM_IVERILOG_LIB, then [COSIM] IVERILOG_LIB, then <iverilog prefix>/lib."""
    env = ctx.env.get("ESIM_IVERILOG_LIB")
    if env and ctx.fs.is_dir(env):
        return env
    cfg = ctx.nghdl("COSIM", "IVERILOG_LIB")
    if cfg and ctx.fs.is_dir(cfg):
        return cfg
    if iverilog:
        real = iverilog.realpath or iverilog.path
        lib = posixpath.join(posixpath.dirname(posixpath.dirname(real)), "lib")
        if ctx.fs.is_dir(lib):
            return lib
    return None


def probe_kicad(ctx: Context, tool: Tool) -> Observation:
    cli_tried, cli_hits = _path_first(ctx, "kicad-cli")
    gui_tried, gui_hits = _path_first(ctx, "kicad")
    tried = cli_tried + gui_tried
    cli = _first(cli_tried)
    version = _run_version(ctx, tool, cli.path if cli else None)
    facts: dict[str, Any] = {"version_source": "kicad-cli" if version is not None else None}
    if version is None or not version.ok:
        fallback = ctx.runner.run(list(tool.get("fallback_version_cmd")))
        facts["fallback"] = fallback
        if fallback.ok and fallback.stdout.strip():
            facts["version_source"] = "dpkg"
    facts["gui"] = _first(gui_tried)
    return _observation(tool, tried, cli_hits or gui_hits, version, facts)


def probe_python(ctx: Context, tool: Tool) -> Observation:
    """eSim's venv interpreter and the imports its GUI needs (G7: the doctor checks none)."""
    py = (
        ctx.location.venv_python
        if ctx.location
        else posixpath.join(ctx.home, ".esim", "env", "bin", "python3")
    )
    cand = ctx.candidate(py, "venv", owner=False)  # a venv symlink: its package says nothing
    tried = [cand]
    version = _run_version(ctx, tool, py if cand.exists else None)
    imports: dict[str, Result] = {}
    if cand.exists:
        # the GUI's PyQt6 modules, then the pip packages eSim imports (hdlparse: NgVeri)
        for module in (*tool.get("import_checks", ()), *tool.get("pip_import_checks", ())):
            imports[module] = ctx.runner.run([py, "-c", f"import {module}"], timeout=IMPORT_TIMEOUT)
    return _observation(tool, tried, (), version, {"imports": MappingProxyType(imports)})


PROBES = {
    "ngspice-nghdl": probe_ngspice,
    "ghdl": probe_ghdl,
    "iverilog": probe_iverilog,
    "kicad": probe_kicad,
    "python-pyqt6": probe_python,
}


def probe_all(
    manifest: Manifest,
    fs: FS | None = None,
    runner: RUNNER | None = None,
    env: Mapping[str, str] | None = None,
    location: Location | None = None,
    smoke: bool = True,
) -> dict[str, Observation]:
    """Observe every tool in the manifest, in install order."""
    ctx = Context(
        fs=fs or HostFS(),
        runner=runner or Runner(),
        env=os.environ if env is None else env,
        location=location,
        smoke=smoke,
    )
    return {name: probe(ctx, manifest.tools[name]) for name in manifest.install_order}


def probe(ctx: Context, tool: Tool) -> Observation:
    return PROBES.get(tool.name, probe_simple)(ctx, tool)
