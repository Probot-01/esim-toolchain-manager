"""``esimtm check-updates`` and ``esimtm update``: newer apt versions, capped at the tested maximum.

    esimtm [--json] check-updates [--refresh]
    esimtm [--json] update [--allow-untested] [--refresh] [--yes] [--dry-run] [--allow-root]

For every tool installed from apt, esimtm reads ``apt-cache policy`` for the
tool's packages (the same lists ``install`` uses) and compares three
versions: the installed one, apt's candidate, and the manifest's tested
maximum (``tested_max`` / ``too_new_from``, decision D11). Each tool gets one
status:

  up-to-date            apt has nothing newer than what is installed
  update-available      apt has a newer version within the tested maximum
  update-beyond-tested  apt's newer versions are all past the tested maximum
                        (KiCad 10 when 9.x is the newest tested, eval F7)
  not-managed           esimtm does not update it with apt: built from source
                        by eSim's nghdl installer (ngspice, Icarus), or eSim
                        runs a binary that no package owns
  not-installed         none of its packages is installed (`esimtm install`)

The ceiling is applied per version, not per package: when apt's candidate is
past the tested maximum but the version table still has a newer version
within it, that one is chosen, as ``apt-get install pkg=version``. A
version apt pins to a negative priority is never chosen, and nothing is ever
downgraded.

``update`` installs exactly those versions, one apt-get call per tool, in
install order, after a confirmation, and probes again. ``--allow-untested``
lifts the ceiling (apt's candidate is used). ``--refresh`` runs ``apt-get
update`` first; without it the answer is only as fresh as the last update
of the package lists.

Exit codes: check-updates 0 nothing to update, 1 updates available within
the tested maximum. update 0 done (or nothing to do), 1 a tool is not
healthy afterwards, 2 usage error, 3 an apt step failed, 4 refused
(unsupported platform, root without --allow-root, no terminal without
--yes, or declined).
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import shlex
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TextIO

from esimtm.classifier import beyond_tested
from esimtm.log import ActionLog
from esimtm.manifest import Manifest, Tool
from esimtm.planner import APT, apt_packages
from esimtm.versions import debian_compare

if TYPE_CHECKING:  # pragma: no cover
    from esimtm.cli import Host, Snapshot

EXIT_OK, EXIT_UPDATES, EXIT_USAGE, EXIT_FAILED, EXIT_REFUSED = 0, 1, 2, 3, 4
SCHEMA_VERSION = 1
DPKG_STATUS = "/var/lib/dpkg/status"

UP_TO_DATE = "up-to-date"
AVAILABLE = "update-available"
BEYOND = "update-beyond-tested"
NOT_MANAGED = "not-managed"
NOT_INSTALLED = "not-installed"
STATUSES = (UP_TO_DATE, AVAILABLE, BEYOND, NOT_MANAGED, NOT_INSTALLED)


# ------------------------------------------------------------ apt-cache policy
@dataclass(frozen=True)
class TableEntry:
    version: str
    priority: int
    sources: tuple[str, ...]  # "500 http://archive.ubuntu.com/ubuntu noble/universe ..."

    @property
    def from_archive(self) -> bool:
        """Offered by a repository, not only remembered by dpkg (the installed copy)."""
        return any(not s.endswith(DPKG_STATUS) for s in self.sources)


@dataclass(frozen=True)
class Policy:
    package: str
    installed: str | None
    candidate: str | None
    table: tuple[TableEntry, ...]


_ENTRY = re.compile(r"^ (?:\*\*\*| {3}) (\S+) (-?\d+)$")
_SOURCE = re.compile(r"^ {8}(-?\d+ .+)$")


def parse_policy(text: str, package: str) -> Policy | None:
    """``apt-cache policy PACKAGE`` output, or None when apt does not know the package.

    Format (apt 2.x, LC_ALL=C):
        kicad:
          Installed: 9.0.9~ubuntu24.04.1
          Candidate: 9.0.9~ubuntu24.04.1
          Version table:
         *** 9.0.9~ubuntu24.04.1 500
                500 https://ppa.launchpadcontent.net/kicad/... noble/main amd64 Packages
                100 /var/lib/dpkg/status
             7.0.11+dfsg-1build4 500
                500 http://archive.ubuntu.com/ubuntu noble/universe amd64 Packages
    """
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.rstrip() == f"{package}:")
    except StopIteration:
        return None
    fields: dict[str, str | None] = {}
    table: list[TableEntry] = []
    current: list[Any] | None = None
    for line in lines[start + 1 :]:
        if line and not line.startswith(" "):
            break  # the next package's block
        stripped = line.strip()
        for name in ("Installed", "Candidate"):
            if stripped.startswith(f"{name}:"):
                value = stripped.split(":", 1)[1].strip()
                fields[name] = None if value in ("", "(none)") else value
        m = _ENTRY.match(line)
        if m:
            current = [m.group(1), int(m.group(2)), []]
            table.append(current)  # type: ignore[arg-type]
            continue
        s = _SOURCE.match(line)
        if s and current is not None:
            current[2].append(s.group(1))
    entries = tuple(TableEntry(v, p, tuple(src)) for v, p, src in table)  # type: ignore[misc]
    return Policy(package, fields.get("Installed"), fields.get("Candidate"), entries)


def upstream(debian_version: str) -> str:
    """The upstream release a Debian version carries: "4:13.2.0-7ubuntu1" -> "13.2.0",
    "9.0.9~ubuntu24.04.1" -> "9.0.9", "4.1.0+dfsg-0ubuntu2.1" -> "4.1.0"."""
    v = debian_version.split(":", 1)[-1]
    m = re.match(r"\d+(?:\.\d+)*", v)
    return m.group(0) if m else v


# --------------------------------------------------------------- the decision
def package_set(tool: Tool, release: str | None) -> tuple[str, ...]:
    """The apt packages to look at for ``tool``: the ones ``install`` would install."""
    pk = tool.get("packages") or {}
    if tool.name == "ghdl":  # the backend packages; "ghdl" and "ghdl-mcode" are never wanted
        return tuple(dict.fromkeys((*pk.get("preferred", ()), *pk.get("fallback", ()))))
    if tool.name == "python-pyqt6":  # only the Qt parts: the base list is half of Ubuntu
        return (*pk.get("qt", ()), *pk.get("qscintilla", ()))
    return apt_packages(tool, release) or ()


@dataclass(frozen=True)
class PackageUpdate:
    package: str
    installed: str | None
    candidate: str | None
    target: str | None  # the version `update` would install, None if none
    newest: str | None  # the newest version newer than installed, whatever the ceiling
    beyond: bool  # newest is past the tested maximum

    @property
    def pin(self) -> str | None:
        return f"{self.package}={self.target}" if self.target else None


@dataclass
class ToolUpdate:
    tool: str
    status: str
    reason: str
    tested_max: str | None
    installed: str | None = None  # upstream version of the tool's first installed package
    available: str | None = None  # upstream version `update` would bring
    newest: str | None = None  # upstream version of the newest one apt has
    packages: list[PackageUpdate] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)  # packages apt does not know

    @property
    def pins(self) -> list[str]:
        return [p.pin for p in self.packages if p.pin]


_Key = functools.cmp_to_key(debian_compare)  # sort Debian versions in dpkg's order


def _newer(a: str, b: str | None) -> bool:
    return b is None or debian_compare(a, b) > 0


def decide_package(tool: Tool, policy: Policy, allow_untested: bool) -> PackageUpdate:
    newer = [
        e.version
        for e in policy.table
        if e.from_archive and e.priority >= 0 and _newer(e.version, policy.installed)
    ]
    newest = max(newer, key=_Key) if newer else None
    within = [v for v in newer if not beyond_tested(tool, upstream(v))]
    if allow_untested:
        within = newer
    if policy.candidate in within:
        target = policy.candidate  # apt's own choice, when the ceiling allows it
    else:
        target = max(within, key=_Key) if within else None
    beyond = bool(newest) and beyond_tested(tool, upstream(newest))
    return PackageUpdate(policy.package, policy.installed, policy.candidate, target, newest, beyond)


def check_tool(
    tool: Tool,
    snap: Snapshot,
    policies: Mapping[str, Policy | None],
    release: str | None,
    allow_untested: bool = False,
) -> ToolUpdate:
    tested = tool.tested_max
    if tool.install_backend != "apt":
        how = {
            "delegate": "built from source by eSim's nghdl/install-nghdl.sh; a newer one comes"
            " with a newer eSim (rerun `esimtm install` from that tree)",
            "manual": "installed by hand",
        }.get(tool.install_backend, tool.install_backend)
        state = snap.states.get(tool.name)
        seen = state.evidence.version if state is not None else None
        return ToolUpdate(tool.name, NOT_MANAGED, how, tested, seen)
    names = package_set(tool, release)
    if not names:
        return ToolUpdate(
            tool.name,
            NOT_MANAGED,
            f"the manifest lists no packages for Ubuntu {release or '?'}",
            tested,
        )
    obs = snap.observations.get(tool.name)
    if tool.name != "python-pyqt6" and obs is not None and obs.present and not obs.package:
        return ToolUpdate(
            tool.name,
            NOT_MANAGED,
            f"eSim runs {obs.binary}, which no package owns; updating apt's"
            " package would not change it",
            tested,
        )
    found = [policies.get(n) for n in names]
    unknown = [n for n, p in zip(names, found, strict=True) if p is None]
    installed = [p for p in found if p is not None and p.installed]
    state = snap.states.get(tool.name)
    seen = state.evidence.version if state is not None else None
    if not installed:
        names_text = names[0] if len(names) == 1 else "none of " + ", ".join(names)
        verb = "is not installed" if len(names) == 1 else "is installed"
        return ToolUpdate(
            tool.name,
            NOT_INSTALLED,
            f"{names_text} {verb}; `esimtm install` installs it",
            tested,
            seen,
            unknown=unknown,
        )
    pkgs = [decide_package(tool, p, allow_untested) for p in installed]
    # the package whose version is the tool's version, when there is one (not for gcc's
    # build-essential or PyQt6's packages, whose versions are not the tool's)
    vp = next((p for p in pkgs if p.package == tool.name or tool.name == "ghdl"), None)
    result = ToolUpdate(
        tool.name,
        UP_TO_DATE,
        "",
        tested,
        seen or (upstream(vp.installed or "") if vp else None),
        packages=pkgs,
        unknown=unknown,
    )
    with_target = [p for p in pkgs if p.target]
    beyond = [p for p in pkgs if p.beyond and p.newest]
    ceiling = f"below {tool.too_new_from}" if tool.too_new_from else tested or "none set"
    newest = max((p.newest for p in beyond), key=_Key) if beyond else None
    base = vp.installed if vp else None
    if newest:
        result.newest = _shown(newest, base)
    if with_target:
        result.status = AVAILABLE
        if vp and vp.target:
            result.available = _shown(vp.target, base)
        result.reason = ", ".join(f"{p.package} {p.installed} -> {p.target}" for p in with_target)
        if newest and not allow_untested:
            result.reason += f"; {newest} is also offered, past the tested maximum ({ceiling})"
    elif newest:
        result.status = BEYOND
        result.reason = (
            f"apt offers {newest}, past the tested maximum ({ceiling}); `esimtm update"
            " --allow-untested` would install it"
        )
    else:
        result.reason = "apt has nothing newer for " + ", ".join(p.package for p in pkgs)
        if result.installed and beyond_tested(tool, result.installed):
            result.reason += f" (already newer than tested, {ceiling})"
    return result


def _shown(version: str, installed: str | None) -> str:
    """The upstream version, or the whole Debian version when only the packaging changed
    (4.1.0+dfsg-0ubuntu2 -> 4.1.0+dfsg-0ubuntu2.1 is a fix, not a new GHDL)."""
    if installed and upstream(version) == upstream(installed):
        return version
    return upstream(version)


def read_policies(runner, names: Sequence[str]) -> dict[str, Policy | None]:
    out: dict[str, Policy | None] = {}
    for name in dict.fromkeys(names):
        res = runner.run(["apt-cache", "policy", name])
        out[name] = parse_policy(res.stdout, name) if res.ok else None
    return out


def policy_packages(manifest: Manifest, release: str | None) -> list[str]:
    """Every package ``check-updates`` asks ``apt-cache policy`` about on ``release``."""
    tools = [manifest.tools[n] for n in manifest.install_order]
    names = [n for t in tools if t.install_backend == "apt" for n in package_set(t, release)]
    return list(dict.fromkeys(names))


def check_all(
    manifest: Manifest, host: Host, snap: Snapshot, allow_untested: bool = False
) -> list[ToolUpdate]:
    release = host.platform.os.version_id if host.platform.os else None
    tools = [manifest.tools[n] for n in manifest.install_order]
    policies = read_policies(host.runner, policy_packages(manifest, release))
    return [check_tool(t, snap, policies, release, allow_untested) for t in tools]


def update_command(pins: Sequence[str]) -> tuple[str, ...]:
    """Upgrade exactly these ``pkg=version`` pins; never install a package that is not there."""
    return (*APT, "install", "-y", "--only-upgrade", "--no-install-recommends", *pins)


# ----------------------------------------------------------------- the commands
def add_parsers(sub: argparse._SubParsersAction) -> None:
    check = sub.add_parser("check-updates", help="newer apt versions, against the tested maximum")
    update = sub.add_parser("update", help="install the updates within the tested maximum")
    for p in (check, update):
        p.add_argument("--refresh", action="store_true", help="run `sudo apt-get update` first")
    update.add_argument(
        "--allow-untested",
        action="store_true",
        help="also install versions past the tested maximum",
    )
    update.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    update.add_argument("--dry-run", action="store_true", help="show what would run and stop")
    update.add_argument("--allow-root", action="store_true", help="allow running as root")


def _json(u: ToolUpdate) -> dict[str, Any]:
    return {
        "tool": u.tool,
        "status": u.status,
        "reason": u.reason,
        "tested_max": u.tested_max,
        "installed": u.installed,
        "available": u.available,
        "newest": u.newest,
        "packages": [
            {
                "package": p.package,
                "installed": p.installed,
                "candidate": p.candidate,
                "target": p.target,
                "newest": p.newest,
                "beyond_tested": p.beyond,
            }
            for p in u.packages
        ],
        "unknown_packages": list(u.unknown),
    }


def render(updates: Sequence[ToolUpdate], width: int) -> str:
    import textwrap

    name_w = max(len(u.tool) for u in updates)
    stat_w = max(len(u.status) for u in updates)
    heads = ["INSTALLED", "UPDATE TO", "NEWEST", "TESTED MAX"]
    rows = [
        [
            u.installed or "-",
            u.available or "-",
            u.newest or "-",
            u.tested_max or "-",
        ]
        for u in updates
    ]
    widths = [max(len(r[i]) for r in [heads, *rows]) for i in range(4)]
    out = [
        "  ".join(
            [
                f"{'TOOL':<{name_w}}",
                f"{'STATUS':<{stat_w}}",
                *(h.ljust(w) for h, w in zip(heads, widths, strict=True)),
            ]
        ).rstrip()
    ]
    for u, row in zip(updates, rows, strict=True):
        cells = [
            u.tool.ljust(name_w),
            u.status.ljust(stat_w),
            *(c.ljust(w) for c, w in zip(row, widths, strict=True)),
        ]
        out.append("  ".join(cells).rstrip())
        indent = " " * (name_w + 2)
        out += textwrap.wrap(
            u.reason,
            max(width - len(indent), 30),
            initial_indent=indent,
            subsequent_indent=indent,
            break_long_words=False,
        )
    counts = {s: sum(u.status == s for u in updates) for s in STATUSES}
    summary = ", ".join(f"{n} {s}" for s, n in counts.items() if n)
    return "\n".join([*out, "", f"{len(updates)} tools: {summary}."]) + "\n"


def _log(host: Host, record: dict[str, Any]) -> None:
    try:
        ActionLog.for_env(host.env).write(record)
    except OSError as exc:
        print(f"esimtm: warning: cannot write the action log: {exc}", file=sys.stderr)


def _refresh(host: Host, text: TextIO) -> str | None:
    """Run apt-get update; the error message, or None."""
    from esimtm.executors import ExecError
    from esimtm.executors.apt import Apt

    print("Refreshing the package lists (sudo apt-get update)...", file=text)
    try:
        Apt(host.runner, lambda line: print(f"    | {line}", file=text)).update()
    except ExecError as exc:
        return f"{exc.message} ({exc.command_line})"
    return None


def run(
    args: argparse.Namespace,
    argv: list[str],
    manifest: Manifest,
    host: Host,
    snapshot: Callable[[], Snapshot],
    out: TextIO,
    ask: Callable[[str], str] = input,
) -> int:
    if args.command == "check-updates":
        return cmd_check(args, argv, manifest, host, snapshot, out)
    return cmd_update(args, argv, manifest, host, snapshot, out, ask)


def _emit(args, out: TextIO, doc: dict[str, Any]) -> None:
    if args.json:
        print(
            json.dumps({"schema_version": SCHEMA_VERSION, **doc}, indent=2, sort_keys=True),
            file=out,
        )


def cmd_check(args, argv, manifest, host, snapshot, out) -> int:
    text = sys.stderr if args.json else out
    if args.refresh:
        error = _refresh(host, text)
        if error:
            print(f"esimtm: apt-get update failed: {error}", file=sys.stderr)
            return EXIT_FAILED
    snap = snapshot()
    updates = check_all(manifest, host, snap)
    code = EXIT_UPDATES if any(u.status == AVAILABLE for u in updates) else EXIT_OK
    _emit(
        args,
        out,
        {
            "command": "check-updates",
            "refreshed": args.refresh,
            "tools": [_json(u) for u in updates],
            "exit_code": code,
        },
    )
    if not args.json:
        out.write(render(updates, host.columns))
        if not args.refresh:
            out.write(
                "From the package lists of the last `apt-get update`"
                " (--refresh updates them first).\n"
            )
        if code == EXIT_UPDATES:
            out.write("Run `esimtm update` to install the updates within the tested maximum.\n")
    _log(
        host,
        {
            "argv": argv,
            "command": "check-updates",
            "updates": {u.tool: u.status for u in updates},
            "exit_code": code,
        },
    )
    return code


def _refusal(args, host: Host) -> str | None:
    p = host.platform
    if not p.can_install:
        return f"update is not supported on this platform ({p.support.value})"
    if p.root and not args.allow_root:
        return "refusing to run as root (esimtm calls sudo itself), or pass --allow-root"
    if not args.yes and not args.dry_run and not host.tty:
        return "no terminal to confirm on: rerun with --yes"
    return None


def cmd_update(args, argv, manifest, host, snapshot, out, ask) -> int:
    from esimtm.executors import ExecError
    from esimtm.executors.apt import Apt

    text = sys.stderr if args.json else out
    doc: dict[str, Any] = {
        "command": "update",
        "dry_run": args.dry_run,
        "allow_untested": args.allow_untested,
        "tools": [],
        "ran": [],
        "failed": None,
        "after": None,
        "exit_code": None,
    }

    def finish(code: int) -> int:
        doc["exit_code"] = code
        _emit(args, out, doc)
        _log(
            host,
            {
                "argv": argv,
                "command": "update",
                "ran": doc["ran"],
                "failed": doc["failed"],
                "exit_code": code,
            },
        )
        return code

    refusal = _refusal(args, host)
    if refusal:
        print(f"esimtm: {refusal}", file=sys.stderr)
        return finish(EXIT_REFUSED)
    if args.refresh and not args.dry_run:
        error = _refresh(host, text)
        if error:
            print(f"esimtm: apt-get update failed: {error}", file=sys.stderr)
            return finish(EXIT_FAILED)
    before = snapshot()
    updates = check_all(manifest, host, before, args.allow_untested)
    doc["tools"] = [_json(u) for u in updates]
    todo = [u for u in updates if u.pins]
    held = [u for u in updates if u.status == BEYOND]
    if not args.json:
        out.write(render(updates, host.columns))
    if not todo:
        print("\nNothing to update" + (" within the tested maximum." if held else "."), file=text)
        return finish(EXIT_OK)
    print("\nWill run:", file=text)
    for u in todo:
        print(f"  {shlex.join(update_command(u.pins))}", file=text)
    if args.dry_run:
        return finish(EXIT_OK)
    if not args.yes:
        answer = ask(f"\nUpdate {len(todo)} tool(s)? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Cancelled; nothing was changed.", file=text)
            return finish(EXIT_REFUSED)
    apt = Apt(host.runner, lambda line: print(f"    | {line}", file=text))
    for i, u in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] update {u.tool}", file=text, flush=True)
        command = update_command(u.pins)
        try:
            apt.run(command)
        except ExecError as exc:
            doc["failed"] = {"tool": u.tool, "message": exc.message, "command": list(command)}
            print(
                f"\nesimtm: update failed: {exc.message}\n  failing command:"
                f" {shlex.join(command)}\n  Nothing after this step was run.",
                file=text,
            )
            return finish(EXIT_FAILED)
        doc["ran"].append({"tool": u.tool, "pins": u.pins})
    after = snapshot()
    doc["after"] = {n: s.state.name for n, s in after.states.items()}
    bad = [u.tool for u in todo if not after.states[u.tool].state.healthy]
    for u in todo:
        state = after.states[u.tool]
        print(f"{u.tool}: {state.state.name} {state.evidence.version or ''}".rstrip(), file=text)
    for tool in bad:
        u = next(x for x in todo if x.tool == tool)
        back = [f"{p.package}={p.installed}" for p in u.packages if p.target and p.installed]
        print(
            f"esimtm: {tool} is not healthy after the update. To go back:\n"
            f"  {shlex.join((*APT, 'install', '-y', '--allow-downgrades', *back))}",
            file=text,
        )
    return finish(EXIT_UPDATES if bad else EXIT_OK)
