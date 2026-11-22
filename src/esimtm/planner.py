"""From tool states to an ordered plan of actions for one profile.

    plan = make_plan(manifest, snapshot, profile="analog")

1. The profile (manifest ``[profiles]``, decision D15) names the tools that
   must end up OK.
2. Each of those that is not OK gets an action, chosen from its state:

     MISSING, OUTDATED          install           (apt packages, or eSim's installer)
     BROKEN                     reinstall         (ghdl: its fallback backend)
     WRONG_VARIANT              switch-variant    (ghdl: purge mcode; ngspice/iverilog:
                                                   eSim's installer), or fix-path when
                                                   ~/.nghdl/config.ini lost NGHDL_HOME
                                                   but the build is still there (eval F8)
     SHADOWED, UNKNOWN_VERSION  manual            (a suggestion; esimtm will not
                                                   delete files it does not own)
     TOO_NEW                    approval-needed   (never downgraded automatically)

3. A tool with an automatic action pulls in its dependencies (``depends_on``,
   and ``backend_depends`` for GHDL's gcc backend) that are not OK, recursively.
4. Actions are ordered by the manifest's install order (Kahn's algorithm,
   computed when the manifest is loaded). The two tools eSim's own
   nghdl/install-nghdl.sh builds (ngspice-nghdl, iverilog) share one action.
5. Each action carries its backend, whether it needs sudo and the network,
   an estimated download, and the exact commands it will run.

Nothing here runs an install. Download sizes come from
``apt-get install --print-uris`` (no root needed, nothing installed).
"""

from __future__ import annotations

import enum
import posixpath
import shlex
import textwrap
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from esimtm.advice import next_step
from esimtm.classifier import State, ToolState
from esimtm.esim_locator import Location
from esimtm.hostfs import FakeFS, HostFS
from esimtm.manifest import Manifest, Tool
from esimtm.probes import Observation
from esimtm.runner import FakeRunner, Runner

APT = (
    "sudo",
    "env",
    "DEBIAN_FRONTEND=noninteractive",  # sudo strips it otherwise (Phase 1: debconf ate stdin)
    "NEEDRESTART_MODE=l",  # no needrestart dialog mid-install (IE:1316-1326)
    "apt-get",
    "-o",
    "DPkg::Lock::Timeout=120",  # wait up to 120 s for another apt/dpkg to finish
)
APT_UPDATE = (*APT, "update")
DELEGATE_SCRIPT = ("./install-nghdl.sh", "--install")  # IE:1036, run from <tree>/nghdl
DELEGATE_TOOLS = ("iverilog", "ngspice-nghdl")


def apt_install(packages: tuple[str, ...]) -> tuple[str, ...]:
    return (*APT, "install", "-y", "--no-install-recommends", *packages)


def apt_purge(packages: tuple[str, ...]) -> tuple[str, ...]:
    return (*APT, "purge", "-y", *packages)


class Kind(enum.StrEnum):
    INSTALL = "install"
    REINSTALL = "reinstall"
    SWITCH_VARIANT = "switch-variant"
    FIX_PATH = "fix-path"
    MANUAL = "manual"
    APPROVAL = "approval-needed"
    QUARANTINE = "quarantine"  # opt-in: move an unowned shadowing file aside (esimtm.quarantine)


@dataclass(frozen=True)
class ConfigEdit:
    """Set ``key = value`` in ``[section]`` of an ini file (backed up first)."""

    path: str
    section: str
    key: str
    value: str

    def describe(self) -> str:
        return f"edit {self.path}: set [{self.section}] {self.key} = {self.value} (backed up first)"


@dataclass(frozen=True)
class Action:
    kind: Kind
    tools: tuple[str, ...]
    backend: str  # "apt", "delegate", "config", "manual"
    reason: str
    commands: tuple[tuple[str, ...], ...] = ()
    cwd: str | None = None
    packages: tuple[str, ...] = ()
    purge: tuple[str, ...] = ()
    fallback: tuple[str, ...] = ()  # apt packages to try if the tool is still not OK after
    ppa: str | None = None
    edit: ConfigEdit | None = None
    after: tuple[tuple[str, ...], ...] = ()  # commands run after the edit (fix-path)
    venv: str | None = None  # create this venv (system site packages) after the packages
    # then pip-install these into it, each optional: a failure only warns (IE:857-866)
    pip: tuple[str, ...] = ()
    quarantine: str | None = None  # the unowned file a quarantine action moves
    needs_sudo: bool = False
    needs_network: bool = False
    download: str = "none"

    @property
    def automatic(self) -> bool:
        return self.kind not in (Kind.MANUAL, Kind.APPROVAL)

    def steps(self) -> list[str]:
        """Everything this action does, as lines a person can read (commands shell-quoted)."""
        lines = []
        # a download action keeps its target in cwd; it runs nothing there
        prefix = f"(in {self.cwd}) " if self.cwd and self.backend != "download" else ""
        if self.edit:
            lines.append(self.edit.describe())
        lines += [prefix + shlex.join(c) for c in (*self.commands, *self.after)]
        if self.venv:
            lines.append(shlex.join(venv_command(self.venv)))
        venv = self.venv or "<venv>"
        lines += [
            shlex.join(pip_command(venv, spec)) + "   (a failure only warns)" for spec in self.pip
        ]
        if self.fallback:
            lines.append("if still not OK: " + shlex.join(apt_install(self.fallback)))
        return lines


def venv_command(venv: str) -> tuple[str, ...]:
    return ("python3", "-m", "venv", "--system-site-packages", venv)  # IE:844-849


def pip_command(venv: str, spec: str) -> tuple[str, ...]:
    return (f"{venv}/bin/pip", "install", spec)  # IE:860-866, inside the activated venv


@dataclass(frozen=True)
class Plan:
    profile: str
    release: str | None
    required: tuple[str, ...]
    actions: tuple[Action, ...]  # automatic, in order
    held: tuple[Action, ...]  # manual or approval-needed: never run automatically
    notes: tuple[str, ...] = ()
    # ~/.esim/config.ini keys install writes after the actions (config.esim_config_changes)
    config_writes: tuple[str, ...] = ()

    @property
    def needs_update(self) -> bool:
        return any(a.backend == "apt" and (a.packages or a.ppa) for a in self.actions)

    @property
    def needs_sudo(self) -> bool:
        return any(a.needs_sudo for a in self.actions)

    @property
    def needs_network(self) -> bool:
        return any(a.needs_network for a in self.actions)


@dataclass
class _Ctx:
    manifest: Manifest
    states: Mapping[str, ToolState]
    observations: Mapping[str, Observation]
    release: str | None
    tree: str | None
    home: str
    fs: HostFS | FakeFS | None
    size_of: Callable[[tuple[str, ...]], str]
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------ package lists
def apt_packages(tool: Tool, release: str | None) -> tuple[str, ...] | None:
    """The apt packages that provide ``tool`` on ``release`` (manifest ``packages``), or None."""
    pk = tool.get("packages") or {}
    if tool.name == "kicad":
        return tuple(pk.get("names", ())) if release in pk else None
    if tool.name == "python-pyqt6":
        return tuple((*pk.get("base", ()), *pk.get("qt", ()), *pk.get("qscintilla", ())))
    if tool.name == "ghdl":
        listed = pk.get(release)
        return tuple(listed) if listed else (tuple(pk.get("preferred", ())) or None)
    listed = pk.get(release)
    return tuple(listed) if listed else None


def kicad_ppa(tool: Tool, release: str | None) -> str | None:
    entry = (tool.get("packages") or {}).get(release) or {}
    source = entry.get("source", "") if isinstance(entry, Mapping) else ""
    return source if source.startswith("ppa:") else None


def apt_package_sets(manifest: Manifest, release: str | None) -> list[tuple[str, ...]]:
    """Every package list the planner may ask apt to size on ``release`` (for fixtures)."""
    sets = []
    for tool in manifest.tools.values():
        if tool.install_backend != "apt":
            continue
        pkgs = apt_packages(tool, release)
        if pkgs:
            sets.append(pkgs)
        pk = tool.get("packages") or {}
        if tool.name == "ghdl" and pk.get("fallback"):
            sets.append(tuple(pk["fallback"]))
        if tool.name == "python-pyqt6":
            sets.append(tuple((*pk.get("qt", ()), *pk.get("qscintilla", ()))))
    return list(dict.fromkeys(sets))


def print_uris_size(runner: Runner | FakeRunner) -> Callable[[tuple[str, ...]], str]:
    """Download size from ``apt-get install --print-uris`` (what apt would fetch, with deps)."""

    def size(packages: tuple[str, ...]) -> str:
        argv = ("apt-get", "install", "--print-uris", "-qq", "--no-install-recommends", *packages)
        res = runner.run(argv, timeout=60)
        if not res.ok:
            return "unknown"
        total = 0
        for line in res.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0].startswith("'") and parts[2].isdigit():
                total += int(parts[2])
        return human_size(total)

    return size


def human_size(n: int) -> str:
    if n == 0:
        return "nothing to download"
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} GB"  # pragma: no cover - loop always returns


# ------------------------------------------------------------- one action
def _manual(state: ToolState, text: str | None = None) -> Action:
    kind = Kind.APPROVAL if state.state is State.TOO_NEW else Kind.MANUAL
    if kind is Kind.APPROVAL:
        text = (
            f"TOO_NEW: needs your approval to downgrade. {state.reason}."
            " esimtm will not downgrade it on its own."
        )
    return Action(kind, (state.tool,), "manual", text or f"{state.state.name}: {next_step(state)}")


def _apt_action(ctx: _Ctx, tool: Tool, state: ToolState, kind: Kind, pkgs, **kw) -> Action:
    commands = []
    ppa = kw.pop("ppa", None)
    if ppa:
        helper = tuple((tool.get("packages") or {}).get("helper_packages", ()))
        commands += [apt_install(helper), ("sudo", "add-apt-repository", "-y", ppa)]
    purge = kw.get("purge", ())
    if purge:
        commands.append(apt_purge(purge))
    if pkgs:
        commands.append(apt_install(pkgs))
    if ppa:
        download = f"unknown (from {ppa}, added first)"
    elif pkgs:
        download = ctx.size_of(pkgs)
    else:
        download = "none"
    return Action(
        kind,
        (tool.name,),
        "apt",
        state.reason,
        commands=tuple(commands),
        packages=tuple(pkgs or ()),
        ppa=ppa,
        needs_sudo=True,
        needs_network=bool(pkgs or ppa),
        download=download,
        **kw,
    )


def _delegate(ctx: _Ctx, state: ToolState, kind: Kind) -> Action:
    nghdl = posixpath.join(ctx.tree, "nghdl") if ctx.tree else None
    script = posixpath.join(nghdl, DELEGATE_SCRIPT[0][2:]) if nghdl else None
    if not script or (ctx.fs is not None and not ctx.fs.is_file(script)):
        where = f" ({script} not found)" if script else ""
        return Action(
            Kind.MANUAL,
            (state.tool,),
            "manual",
            f"{state.state.name}: eSim's installer builds this, but no eSim tree was found"
            f"{where}. Download eSim {ctx.manifest.esim.version}, then run"
            " `nghdl/install-nghdl.sh --install` in it, or pass --esim-home <tree>.",
        )
    return Action(
        kind,
        (state.tool,),
        "delegate",
        state.reason,
        commands=(DELEGATE_SCRIPT,),
        cwd=nghdl,
        needs_sudo=True,  # the script runs sudo apt-get itself (IN:163-189)
        needs_network=True,  # Icarus is cloned from GitHub (IN:398)
        download="unknown (eSim builds ngspice and Icarus from source)",
    )


def action_for(ctx: _Ctx, state: ToolState) -> Action | None:
    """The action for one tool not OK, or None when it is OK."""
    s = state.state
    if s is State.OK:
        return None
    if s in (State.TOO_NEW, State.SHADOWED, State.UNKNOWN_VERSION):
        return _manual(state)
    tool = ctx.manifest.tools[state.tool]
    obs = ctx.observations[state.tool]
    kind = {State.BROKEN: Kind.REINSTALL, State.WRONG_VARIANT: Kind.SWITCH_VARIANT}.get(
        s, Kind.INSTALL
    )

    if tool.name == "ngspice-nghdl":
        build = obs.facts.get("nghdl_build")
        if s is State.WRONG_VARIANT and build and not obs.facts.get("nghdl_home"):
            return _fix_nghdl_home(ctx, state, obs, build)
        return _delegate(ctx, state, kind)
    if tool.install_backend == "delegate":
        return _delegate(ctx, state, kind)

    pk = tool.get("packages") or {}
    if tool.name == "ghdl":
        if s is State.WRONG_VARIANT and not obs.package:
            return _manual(
                state,
                f"WRONG_VARIANT: {obs.binary} is not from any package, so esimtm will not"
                f" remove it. Remove or rename it, then rerun. ({state.reason})",
            )
        if s is State.WRONG_VARIANT:
            return _apt_action(
                ctx, tool, state, kind, apt_packages(tool, ctx.release),
                purge=tuple(pk.get("never", ())), fallback=tuple(pk.get("fallback", ())),
            )  # fmt: skip
        if s is State.BROKEN:  # the active backend cannot compile: use the fallback (IN:250-258)
            return _apt_action(ctx, tool, state, kind, tuple(pk.get("fallback", ())))
        return _apt_action(
            ctx, tool, state, kind, apt_packages(tool, ctx.release),
            fallback=tuple(pk.get("fallback", ())),
        )  # fmt: skip

    if tool.name == "python-pyqt6":
        venv = posixpath.join(ctx.home, ".esim", "env")
        if s is State.MISSING:  # a new venv gets eSim's pip pins too, as install-eSim.sh does
            pins = tuple(tool.get("pip_pins", ()))
            return _apt_action(ctx, tool, state, kind, apt_packages(tool, ctx.release), venv=venv,
                               pip=pins)  # fmt: skip
        qt = tuple((*pk.get("qt", ()), *pk.get("qscintilla", ())))
        obs = ctx.observations.get(tool.name)
        failed = [m for m, r in (obs.facts.get("imports", {}) if obs else {}).items() if not r.ok]
        pins_for = tool.get("pip_module_pins", {})
        pins = tuple(dict.fromkeys(pins_for[m] for m in failed if m in pins_for))
        if pins and all(m in pins_for for m in failed):  # only eSim's pip packages are missing
            return _apt_action(ctx, tool, state, kind, (), venv=venv, pip=pins)
        return _apt_action(ctx, tool, state, kind, qt, venv=venv if pins else None, pip=pins)

    pkgs = apt_packages(tool, ctx.release)
    if not pkgs:
        return _manual(
            state,
            f"{s.name}: the manifest lists no packages for Ubuntu {ctx.release or '?'}."
            f" {next_step(state)}",
        )
    ppa = kicad_ppa(tool, ctx.release) if tool.name == "kicad" else None
    return _apt_action(ctx, tool, state, kind, pkgs, ppa=ppa)


def _fix_nghdl_home(ctx: _Ctx, state: ToolState, obs: Observation, build: str) -> Action:
    """eval F8 / doctor gap G6: the build is fine; only the config lost NGHDL_HOME."""
    cfg = posixpath.join(ctx.home, ".nghdl", "config.ini")
    edit = ConfigEdit(cfg, "NGHDL", "NGHDL_HOME", build)
    after: list[tuple[str, ...]] = []
    first = obs.path_hits[0] if obs.path_hits else None
    if first and first.package and "ngspice" in first.package.split(", "):
        # apt's ngspice replaced the /usr/bin/ngspice symlink eSim makes (IN:353-356)
        after += [
            apt_purge(("ngspice",)),
            ("sudo", "ln", "-sf", posixpath.join(build, "install_dir", "bin", "ngspice"),
             "/usr/bin/ngspice"),
        ]  # fmt: skip
    return Action(
        Kind.FIX_PATH,
        (state.tool,),
        "config",
        state.reason,
        edit=edit,
        after=tuple(after),
        needs_sudo=bool(after),
    )


# ------------------------------------------------------------------- plan
def _dependencies(tool: Tool) -> list[str]:
    deps = list(tool.depends_on)
    for names in (tool.get("backend_depends") or {}).values():
        deps += [d for d in names if d not in deps]
    return deps


def make_plan(
    manifest: Manifest,
    states: Mapping[str, ToolState],
    observations: Mapping[str, Observation],
    location: Location,
    profile: str,
    release: str | None,
    fs: HostFS | FakeFS | None = None,
    runner: Runner | FakeRunner | None = None,
    esim_home: str | None = None,
) -> Plan:
    """The ordered plan that brings every tool of ``profile`` to OK (see the module docstring)."""
    if profile not in manifest.profiles:
        raise KeyError(f"unknown profile {profile!r} (known: {', '.join(manifest.profiles)})")
    ctx = _Ctx(
        manifest,
        states,
        observations,
        release,
        esim_home or location.tree,
        location.home_dir,
        fs,
        print_uris_size(runner) if runner is not None else (lambda pkgs: "unknown"),
    )
    required = manifest.profiles[profile]
    chosen: dict[str, Action] = {}
    queue = list(required)
    seen: set[str] = set()
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        action = action_for(ctx, states[name])
        if action is None:
            continue
        chosen[name] = action
        if action.automatic:
            queue += [d for d in _dependencies(manifest.tools[name]) if d not in seen]

    order = {name: i for i, name in enumerate(manifest.install_order)}
    ordered = sorted(chosen.items(), key=lambda kv: order[kv[0]])
    automatic = [a for _, a in ordered if a.automatic]
    held = tuple(a for _, a in ordered if not a.automatic)
    return Plan(profile, release, tuple(required), tuple(_merge_delegates(automatic)), held)


def _merge_delegates(actions: list[Action]) -> list[Action]:
    """ngspice-nghdl and iverilog come from the same run of install-nghdl.sh: run it once,
    at the position of the last of them (all their dependencies come earlier)."""
    delegates = [a for a in actions if a.backend == "delegate"]
    if len(delegates) < 2:
        return actions
    merged = Action(
        delegates[-1].kind,
        tuple(t for a in delegates for t in a.tools),
        "delegate",
        "; ".join(f"{a.tools[0]}: {a.reason}" for a in delegates),
        commands=delegates[-1].commands,
        cwd=delegates[-1].cwd,
        needs_sudo=True,
        needs_network=True,
        download=delegates[-1].download,
    )
    out = [a for a in actions if a.backend != "delegate"]
    last = max(i for i, a in enumerate(actions) if a.backend == "delegate")
    position = sum(1 for a in actions[:last] if a.backend != "delegate")
    out.insert(position, merged)
    return out


# ------------------------------------------------------------------ output
def render_plan(plan: Plan, width: int = 100) -> str:
    title = f"Plan for profile {plan.profile!r}"
    if plan.release:
        title += " on Windows" if plan.release == "windows" else f" on Ubuntu {plan.release}"
    lines = [title, f"Tools in the profile: {', '.join(plan.required)}", ""]
    if not plan.actions and not plan.held and not plan.config_writes:
        lines.append("Nothing to do: every tool in the profile is OK.")
        return "\n".join(lines) + "\n"
    if plan.actions:
        flags = [f for f, on in (("sudo", plan.needs_sudo), ("network", plan.needs_network)) if on]
        lines.append(
            f"{len(plan.actions)} action(s)"
            + (f", needs {' and '.join(flags)}" if flags else "")
            + ":"
        )
        if plan.needs_update:
            lines.append(f"  0. refresh package lists: {shlex.join(APT_UPDATE)}")
        for i, a in enumerate(plan.actions, 1):
            tags = [a.backend] + [t for t, on in (("sudo", a.needs_sudo),
                                                   ("network", a.needs_network)) if on]  # fmt: skip
            head = f"  {i}. {a.kind.value} {', '.join(a.tools)} [{', '.join(tags)}]"
            lines.append(head + (f", download: {a.download}" if a.download != "none" else ""))
            lines += textwrap.wrap(
                a.reason, max(width - 5, 40), initial_indent="     why: ",
                subsequent_indent="          ", break_long_words=False, break_on_hyphens=False,
            )  # fmt: skip
            lines += [f"     $ {step}" for step in a.steps()]
    else:
        lines.append("No automatic actions.")
    if plan.config_writes:
        lines += ["", "Then write ~/.esim/config.ini as eSim's installer does (snapshot first;"
                  " NgVeri needs it):"]  # fmt: skip
        lines += [f"  {w}" for w in plan.config_writes]
    if plan.held:
        lines += ["", "Needs you (esimtm will not do these on its own):"]
        for a in plan.held:
            lines += textwrap.wrap(
                f"{', '.join(a.tools)}: {a.reason}", max(width - 4, 40), initial_indent="  - ",
                subsequent_indent="    ", break_long_words=False, break_on_hyphens=False,
            )  # fmt: skip
    return "\n".join(lines) + "\n"


def plan_json(plan: Plan) -> dict:
    def action(a: Action) -> dict:
        return {
            "kind": a.kind.value,
            "tools": list(a.tools),
            "backend": a.backend,
            "automatic": a.automatic,
            "reason": a.reason,
            "commands": [list(c) for c in a.commands],
            "after": [list(c) for c in a.after],
            "cwd": a.cwd,
            "packages": list(a.packages),
            "purge": list(a.purge),
            "fallback": list(a.fallback),
            "ppa": a.ppa,
            "config_edit": (
                {
                    "path": a.edit.path,
                    "section": a.edit.section,
                    "key": a.edit.key,
                    "value": a.edit.value,
                }
                if a.edit
                else None
            ),  # fmt: skip
            "venv": a.venv,
            "pip": list(a.pip),
            "quarantine": a.quarantine,
            "needs_sudo": a.needs_sudo,
            "needs_network": a.needs_network,
            "download": a.download,
        }

    return {
        "profile": plan.profile,
        "release": plan.release,
        "required": list(plan.required),
        "refresh_package_lists": list(APT_UPDATE) if plan.needs_update else None,
        "actions": [action(a) for a in plan.actions],
        "held": [action(a) for a in plan.held],
        "config_writes": list(plan.config_writes),
        "needs_sudo": plan.needs_sudo,
        "needs_network": plan.needs_network,
    }
