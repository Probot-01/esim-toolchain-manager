"""The esimtm command line.

    esimtm [--json] [--manifest PATH] status [--deep]
    esimtm [--json] [--manifest PATH] verify [--profile P]
    esimtm [--json] [--manifest PATH] doctor
    esimtm [--json] log [--tail N]
    esimtm [--json] plan --profile {analog,digital,full} [--esim-home TREE]
    esimtm [--json] install --profile P [--yes] [--dry-run] [--allow-root] [--esim-home TREE]
    esimtm [--json] config {show,apply,rollback} ...   (esimtm.config)
    esimtm [--json] check-updates | update [--allow-untested] ...   (esimtm.updates)
    esimtm --version

``status`` shows one row per tool: state, version, path and the reason.
``status --deep`` also runs the use-emulating checks (esimtm.verify): a
failing check makes its tool BROKEN, with the check's message. ``verify``
runs only the checks and shows each one.
``doctor`` adds eSim's own doctor (ToolchainCheck, through the adapter) next
to each verdict, marks where the two disagree, and gives a next step for
every problem. ``log`` shows the most recent entries of the action log.
``plan`` shows what ``install`` would do for a profile; ``install`` does it
(esimtm.installer).
``--json`` prints the stable JSON described in docs/json-schema.md instead.

Exit codes:
  0  every tool is OK (TOO_NEW counts as OK: it is a warning)
  1  problems found
  2  usage error (bad arguments, unreadable or invalid manifest)
  3  an install step failed; this run's config edits were rolled back
  4  refused: install on an unsupported platform, as root without --allow-root,
     without a terminal and without --yes, or declined at the prompt

Everything a command looks at comes in through a ``Host`` (filesystem,
runner, environment, platform facts, terminal), so tests run the real CLI
against fixture machines.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import textwrap
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, TextIO

from esimtm import __version__, classifier
from esimtm import flows as flows_mod
from esimtm.advice import next_step
from esimtm.classifier import State, ToolState
from esimtm.doctor_adapter import Adapter, run_doctor
from esimtm.esim_locator import Location, locate
from esimtm.hostfs import FakeFS, HostFS
from esimtm.log import ActionLog
from esimtm.manifest import DEFAULT_MANIFEST, Manifest, ManifestError, load_manifest
from esimtm.platform import PlatformInfo, detect, detect_windows
from esimtm.probes import Observation, probe_all
from esimtm.runner import FakeRunner, Runner

SCHEMA_VERSION = 1
EXIT_OK, EXIT_PROBLEMS, EXIT_USAGE, EXIT_ROLLED_BACK, EXIT_REFUSED = 0, 1, 2, 3, 4
WINDOWS_LATER = ("update",)  # commands with no Windows backend yet
LIST_LAYOUT_BELOW = 80  # columns
MIN_REASON_WIDTH = 40  # narrower than this: reasons go under each row
HEADS = ["TOOL", "STATE", "VERSION", "PATH", "REASON"]


@dataclass
class Host:
    """The machine a command looks at. ``Host.real()`` is this one."""

    fs: HostFS | FakeFS
    runner: Runner | FakeRunner
    env: Mapping[str, str]
    platform: PlatformInfo
    doctor: Callable[[str | None], Adapter] = run_doctor
    width: int | None = None  # None: ask the terminal
    tty: bool = False
    smoke: bool = True
    clock: Callable[[], float] = time.monotonic  # for check durations
    esim_home: str | None = None  # Windows: --esim-home, for the locator

    @classmethod
    def real(cls) -> Host:
        platform = detect_windows() if os.name == "nt" else detect()
        return cls(HostFS(), Runner(), os.environ, platform, tty=sys.stdout.isatty())

    @property
    def columns(self) -> int:
        return self.width or shutil.get_terminal_size((100, 24)).columns

    @property
    def color(self) -> bool:
        return self.tty and "NO_COLOR" not in self.env


@dataclass
class Snapshot:
    manifest: Manifest
    platform: PlatformInfo
    location: Location
    states: dict[str, ToolState]
    adapter: Adapter | None = None
    notes: list[str] = field(default_factory=list)
    observations: dict[str, Observation] = field(default_factory=dict)
    checks: list = field(default_factory=list)  # verify.CheckResult, when run
    # ~/.nghdl/config.ini problems that block a flow (esimtm.config findings)
    config_problems: list = field(default_factory=list)
    # flows this eSim install cannot run by design (Windows: esimtm.windows.unavailable)
    unavailable: dict = field(default_factory=dict)

    @property
    def problems(self) -> list[ToolState]:
        return [s for s in self.states.values() if not s.state.healthy]

    @property
    def exit_code(self) -> int:
        return EXIT_PROBLEMS if self.problems or self.config_problems else EXIT_OK


def take_snapshot(manifest: Manifest, host: Host, with_doctor: bool) -> Snapshot:
    """Locate eSim, probe every tool, optionally run eSim's doctor, classify."""
    if host.platform.windows:  # eSim's Windows layout (esimtm.windows, D21)
        from esimtm import windows

        return windows.take_snapshot(manifest, host, host.esim_home)
    location = locate(host.fs, host.runner, host.env, manifest.esim.version)
    observations = probe_all(manifest, host.fs, host.runner, host.env, location, host.smoke)
    adapter = host.doctor(location.tree) if with_doctor else None
    release = host.platform.os.version_id if host.platform.os else None
    findings = adapter.findings if adapter else None
    states = classifier.classify(manifest, observations, findings, release)
    snap = Snapshot(manifest, host.platform, location, states, adapter, observations=observations)
    snap.config_problems = config_problems(host, snap)
    return snap


def config_problems(host: Host, snap: Snapshot) -> list:
    """The ~/.nghdl/config.ini findings that block an eSim flow (esimtm.config.check)."""
    from esimtm import config

    home = host.env.get("HOME") or "/root"
    try:
        findings = config.check(host.fs, home, config.read_configs(host.fs, home), snap)
    except OSError:
        return []
    return [f for f in findings
            if f.level == "problem" and (f.file, f.code) in config.FLOWS_BY_CODE]  # fmt: skip


def _short_problem(message: str) -> str:
    """The first clause of a config finding, for a flow line."""
    first = re.split(r": | \(|; ", message, maxsplit=1)[0]
    return re.sub(r"^(/home/[^/]+|/root)/", "~/", first)


# ---------------------------------------------------------------------- text
_COLORS = {"red": "31", "yellow": "33", "green": "32"}


def _state_color(state: State) -> str:
    if state is State.OK:
        return "green"
    if state in (State.TOO_NEW, State.UNKNOWN_VERSION):
        return "yellow"
    return "red"


def _paint(text: str, color: str, on: bool) -> str:
    return f"\033[{_COLORS[color]}m{text}\033[0m" if on else text


def _next_step(snap: Snapshot, state: ToolState) -> str:
    if snap.platform.windows:
        from esimtm import windows

        return windows.next_step(state)
    return next_step(state)


def _header(snap: Snapshot) -> list[str]:
    osr = snap.platform.os
    where = (osr.pretty_name or f"{osr.id} {osr.version_id}") if osr else "unknown OS"
    loc = snap.location
    if loc.active:
        esim = f"eSim {loc.active.version or '?'} ({loc.active.kind}, {loc.active.home})"
    else:
        esim = "eSim: not found (its tools can still be checked)"
    lines = [
        f"esimtm {__version__}, manifest for eSim {snap.manifest.esim.version}",
        f"{where}, {snap.platform.arch}, support: {snap.platform.support.value}"
        + (", WSL" if snap.platform.wsl else ""),
        esim,
    ]
    return lines + [f"  note: {f.message}" for f in loc.findings]


_SOURCES = {
    "path": "found on PATH",
    "nghdl:NGHDL_HOME": "eSim's NGHDL build ([NGHDL] NGHDL_HOME)",
    "cosim:IVERILOG": "eSim's Icarus build ([COSIM] IVERILOG)",
    "bundled": "bundled with eSim",
    "venv": "eSim's venv, PyQt6 imports work",
}


def shown_reason(s: ToolState) -> str:
    """The reason column: the classifier's reason, or for OK a short "where from"."""
    if s.state is not State.OK:
        return s.reason
    if s.evidence.package:
        return f"package {s.evidence.package}"
    source = s.evidence.source or ""
    return _SOURCES.get(source, source.replace("env:", "$") or "found")


def _wrap(text: str, width: int, **kw: str) -> list[str]:
    return textwrap.wrap(text, width, break_long_words=False, break_on_hyphens=False, **kw)


def _short(path: str | None, home: str) -> str:
    """A path for display: "-" when absent, the home directory shown as "~"."""
    if not path:
        return "-"
    if home and home != "/" and (path == home or path.startswith(home.rstrip("/") + "/")):
        return "~" + path[len(home.rstrip("/")) :]
    return path


def _rows(snap: Snapshot) -> tuple[list[list[str]], list[State]]:
    home = snap.location.home_dir
    rows = [
        [
            s.tool,
            s.state.name,
            s.evidence.version or "-",
            _short(s.evidence.path, home),
            shown_reason(s),
        ]
        for s in snap.states.values()
    ]
    return rows, [s.state for s in snap.states.values()]


def _table(
    rows: list[list[str]], states: list[State], width: int, color: bool, below: bool
) -> list[str]:
    """Aligned columns. The reason wraps in the last column, or (``below``) on its own
    lines under each row, indented to the STATE column, when the columns leave too little room."""
    fixed = [max(len(r[i]) for r in [HEADS, *rows]) for i in range(4)]
    indent = fixed[0] + 2 if below else sum(fixed) + 2 * 4
    heads = HEADS[:4] + ([] if below else HEADS[4:])
    out: list[str] = []
    for row, st in [(heads, None), *zip(rows, states, strict=True)]:
        cells = [c.ljust(w) for c, w in zip(row[:4], fixed, strict=True)]
        if st is not None:
            cells[1] = _paint(cells[1], _state_color(st), color)
        wrapped = (_wrap(row[4], width - indent) if len(row) > 4 else []) or [""]
        if below:
            out.append("  ".join(cells).rstrip())
            out += [" " * indent + w for w in wrapped if w]
        else:
            out.append(("  ".join(cells) + "  " + wrapped[0]).rstrip())
            out += [" " * indent + w for w in wrapped[1:]]
    return out


def _listing(rows: list[list[str]], states: list[State], width: int, color: bool) -> list[str]:
    """One block per tool, for terminals under 80 columns."""
    out: list[str] = []
    for row, st in zip(rows, states, strict=True):
        out.append(f"{row[0]}: {_paint(row[1], _state_color(st), color)}")
        out += [f"  {label}: {value}" for label, value in (("version", row[2]), ("path", row[3]))]
        out += _wrap(row[4], max(width, 30), initial_indent="  reason: ", subsequent_indent="    ")
    return out


def render_tools(snap: Snapshot, width: int, color: bool) -> list[str]:
    rows, states = _rows(snap)
    if width < LIST_LAYOUT_BELOW:
        return _listing(rows, states, width, color)
    fixed = sum(max(len(r[i]) for r in [HEADS, *rows]) for i in range(4)) + 8
    return _table(rows, states, width, color, below=width - fixed < MIN_REASON_WIDTH)


def _summary(snap: Snapshot) -> str:
    total, bad = len(snap.states), snap.problems
    warn = [s.tool for s in snap.states.values() if s.state is State.TOO_NEW]
    text = f"{total} tools: {total - len(bad)} OK"
    if warn:
        text += f" ({', '.join(warn)} newer than tested)"
    if bad:
        text += f", {len(bad)} with problems: " + ", ".join(f"{s.tool} {s.state.name}" for s in bad)
    return text + "."


def _run_checks(snap: Snapshot, host: Host, tools=None, optional=()) -> list:
    """The use-emulating checks for this platform, plus the optional ones asked for."""
    from esimtm import verify

    if host.platform.windows:
        from esimtm import windows_verify

        results = windows_verify.run_checks(snap.observations, host.runner, host.fs, tools,
                                            host.clock)  # fmt: skip
        return results + [verify.CheckResult(name, "kicad", False, "Linux only (it runs eeschema"
                                             " under Xvfb)", ran=False) for name in optional]
    return verify.run_checks(snap.observations, host.runner, host.fs, tools, host.clock,
                             optional)  # fmt: skip


def run_deep_checks(snap: Snapshot, host: Host, tools=None, optional=()) -> Snapshot:
    """Run the use-emulating checks and fold failures into the states (BROKEN)."""
    from esimtm import verify

    results = _run_checks(snap, host, tools, optional)
    snap.states = verify.apply_checks(snap.states, results)
    snap.checks = results
    return snap


def _checks_section(snap: Snapshot, width: int) -> list[str]:
    if not snap.checks:
        return []
    from esimtm import verify

    return ["", "Use-emulating checks:", verify.render_checks(snap.checks, width).rstrip("\n")]


def _flows(snap: Snapshot) -> list:
    from esimtm.config import FLOWS_BY_CODE

    blocked: dict[str, list[str]] = {}
    for f in snap.config_problems:
        for flow in FLOWS_BY_CODE[(f.file, f.code)]:
            blocked.setdefault(flow, []).append(_short_problem(f.message))
    return flows_mod.readiness(
        snap.manifest.flows, snap.states, blocked, snap.observations, snap.checks,
        snap.unavailable,
    )  # fmt: skip


def _flows_section(snap: Snapshot) -> list[str]:
    rendered = flows_mod.render(_flows(snap))
    out = ["", *rendered] if rendered else []
    if snap.config_problems:
        n = len(snap.config_problems)
        out.append(
            f"eSim's config files: {n} problem{'s that block' if n != 1 else ' that blocks'}"
            " eSim flows;"
            " `esimtm config show` explains, `config apply` repairs what it can."
        )
    return out


def render_status(snap: Snapshot, width: int, color: bool) -> str:
    lines = [*_header(snap), "", *render_tools(snap, width, color), "", _summary(snap)]
    lines += _flows_section(snap)
    lines += _checks_section(snap, width)
    if snap.problems or snap.config_problems:
        lines.append("Run `esimtm doctor` for next steps.")
    return "\n".join(lines) + "\n"


def render_doctor(snap: Snapshot, width: int, color: bool) -> str:
    lines = [*_header(snap), "", *render_tools(snap, width, color), "", _summary(snap)]
    lines += [*_flows_section(snap), ""]
    adapter = snap.adapter
    lines.append("eSim's own doctor (src/maker/ToolchainCheck.py):")
    if adapter is None or not adapter.available:
        reason = adapter.reason if adapter else "not run"
        lines.append(f"  not available: {reason}. esimtm's own checks above still apply.")
    else:
        failed = [f.key for f in adapter.findings if not f.ok]
        lines.append(
            f"  {len(adapter.findings)} checks, {len(failed)} failed"
            + (": " + ", ".join(failed) if failed else ".")
        )
        lines += ["", f"  {'TOOL':<14} {'ESIMTM':<15} {'ESIM DOCTOR':<12} AGREE"]
        for s in snap.states.values():
            doc = {True: "OK", False: "problem", None: "no check"}[s.doctor_ok]
            agree = "-" if s.doctor_ok is None else ("NO" if s.differs_from_doctor else "yes")
            if agree == "NO":
                agree = _paint(agree, "red", color)
            lines.append(f"  {s.tool:<14} {s.state.name:<15} {doc:<12} {agree}")
    if snap.problems:
        lines += ["", "Next steps:"]
        for s in snap.problems:
            lines += _wrap(
                f"{s.tool}: {_next_step(snap, s)}",
                max(width - 2, 30),
                initial_indent="  - ",
                subsequent_indent="    ",
            )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- JSON
def snapshot_json(snap: Snapshot, command: str, manifest_label: str) -> dict[str, Any]:
    """The JSON document of docs/json-schema.md (schema_version 1)."""
    osr, loc = snap.platform.os, snap.location
    data: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "esimtm_version": __version__,
        "command": command,
        "manifest": {"path": manifest_label, "esim_version": snap.manifest.esim.version},
        "platform": {
            "os_id": osr.id if osr else None,
            "version_id": osr.version_id if osr else None,
            "pretty_name": osr.pretty_name if osr else None,
            "support": snap.platform.support.value,
            "wsl": snap.platform.wsl,
            "arch": snap.platform.arch,
        },
        "esim": {
            "status": loc.status.value,
            "kind": loc.active.kind if loc.active else None,
            "home": loc.active.home if loc.active else None,
            "version": loc.active.version if loc.active else None,
            "config_home": loc.config_home,
            "launcher_home": loc.launcher_home,
            "issues": [
                {"issue": f.issue.value, "message": f.message, "path": f.path} for f in loc.findings
            ],
        },
        "tools": [
            {
                "tool": s.tool,
                "state": s.state.name,
                "healthy": s.state.healthy,
                "reason": s.reason,
                "version": s.evidence.version,
                "path": s.evidence.path,
                "realpath": s.evidence.realpath,
                "package": s.evidence.package,
                "source": s.evidence.source,
                "facts": dict(s.evidence.extra),
                "also": [{"state": v.state.name, "reason": v.reason} for v in s.also],
                "next_step": _next_step(snap, s),
                "doctor_ok": s.doctor_ok,
            }
            for s in snap.states.values()
        ],
        "summary": {
            "total": len(snap.states),
            "healthy": len(snap.states) - len(snap.problems),
            "problems": [s.tool for s in snap.problems],
        },
        "flows": flows_mod.to_json(_flows(snap)),
        "config_problems": [
            {"file": f.file, "code": f.code, "message": f.message, "fix": f.fix}
            for f in snap.config_problems
        ],
        "notes": list(snap.notes),
        "exit_code": snap.exit_code,
    }
    if snap.checks:
        from esimtm import verify

        data["checks"] = [verify.check_json(r) for r in snap.checks]
    if command == "doctor":
        adapter = snap.adapter
        data["doctor"] = {
            "available": bool(adapter and adapter.available),
            "reason": adapter.reason if adapter else "not run",
            "findings": [
                {
                    "key": f.key,
                    "label": f.label,
                    "ok": f.ok,
                    "path": f.path,
                    "detail": f.detail,
                    "hint": f.hint,
                    "flows": list(f.flows),
                }
                for f in (adapter.findings if adapter else ())
            ],
            "disagreements": [s.tool for s in snap.states.values() if s.differs_from_doctor],
        }
    return data


# ---------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="esimtm",
        description="eSim-aware toolchain manager: checks, installs and verifies eSim's tools.",
        epilog="Exit codes: 0 all OK, 1 problems found, 2 usage error.",
    )
    parser.add_argument("--version", action="version", version=f"esimtm {__version__}")
    parser.add_argument("--json", action="store_true", help="print JSON (docs/json-schema.md)")
    parser.add_argument(
        "--manifest", metavar="PATH", help=f"tool manifest (default: {DEFAULT_MANIFEST.name})"
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    status = sub.add_parser("status", help="show every tool's state")
    status.add_argument("--deep", action="store_true", help="also run the use-emulating checks")
    verify = sub.add_parser("verify", help="run the use-emulating checks (esimtm.verify)")
    verify.add_argument(
        "--profile",
        choices=("analog", "digital", "full"),
        help="only the checks of this profile's tools",
    )
    for p in (status, verify):
        p.add_argument("--gui", action="store_true",
                       help="also open a schematic in KiCad's editor under Xvfb (optional"
                       " kicad-gui check; Linux, needs xvfb-run and xwininfo)")  # fmt: skip
    sub.add_parser("doctor", help="status plus eSim's own doctor, side by side, with next steps")
    log = sub.add_parser("log", help="show recent action-log entries")
    log.add_argument("--tail", type=int, default=10, metavar="N", help="entries (default 10)")
    profiles = ("analog", "digital", "full")
    plan = sub.add_parser("plan", help="show what install would do for a profile")
    install = sub.add_parser("install", help="install or repair the tools of a profile")
    for p in (plan, install):
        p.add_argument(
            "--profile", choices=profiles, required=True, help="see docs/decisions.md D15"
        )
        p.add_argument("--esim-home", metavar="TREE", help="eSim tree to build ngspice from")
    install.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    install.add_argument("--dry-run", action="store_true", help="show the plan and stop")
    install.add_argument("--allow-root", action="store_true", help="allow running as root")
    for p in (plan, install):
        p.add_argument(
            "--quarantine-unowned", action="store_true",
            help="move an unowned file that shadows a packaged tool aside (reversible:"
            " `esimtm quarantine restore`), instead of only suggesting it",
        )  # fmt: skip
    from esimtm import quarantine

    quarantine.add_parser(sub)
    from esimtm import config  # the config subcommands live with their code

    config.add_parser(sub)
    from esimtm import updates  # check-updates and update live with their code

    updates.add_parsers(sub)
    return parser


def _platform_summary(p: PlatformInfo) -> str:
    osr = f"{p.os.id} {p.os.version_id}" if p.os else "unknown"
    return f"{osr} {p.arch}" + (" wsl" if p.wsl else "")


def _cmd_log(args: argparse.Namespace, host: Host, out: TextIO) -> int:
    if args.tail < 1:
        print("esimtm: --tail must be at least 1", file=sys.stderr)
        return EXIT_USAGE
    log = ActionLog.for_env(host.env)
    records = log.read(args.tail)
    if args.json:
        doc = {"schema_version": SCHEMA_VERSION, "log": str(log.path), "entries": records}
        print(json.dumps(doc, indent=2, sort_keys=True), file=out)
        return EXIT_OK
    if not records:
        print(f"No entries yet in {log.path}.", file=out)
        return EXIT_OK
    for r in records:
        if r.get("event") == "action":  # one install step: start or end
            tools = ", ".join(r.get("tools", []))
            if r.get("phase") == "end":
                ok = r.get("ok")
                detail = (
                    f"ok ({r.get('seconds', '?')} s)" if ok else f"FAILED: {r.get('error', '')}"
                )
            else:
                detail = "started"
            kind = r.get("kind", "?")
            print(f"{r.get('ts', '?')}  step {r.get('n', '?')}  {kind} {tools}: {detail}", file=out)
            continue
        if r.get("event") == "config":  # install wrote ~/.esim/config.ini
            what = "; ".join(r.get("changes", []))
            print(f"{r.get('ts', '?')}  install wrote ~/.esim/config.ini: {what}"
                  f"  snapshot {r.get('snapshot', '?')}", file=out)  # fmt: skip
            continue
        bad = [f"{t}={s}" for t, s in r.get("tools", {}).items() if s not in ("OK", "TOO_NEW")]
        detail = "all OK" if not bad else "problems: " + ", ".join(bad)
        if "tools" not in r:  # a config command: no probe states in the record
            detail = f"snapshot {r['snapshot']}" if r.get("snapshot") else ""
        line = f"{r.get('ts', '?')}  exit {r.get('exit_code', '?')}  esimtm "
        print(line + " ".join(r.get("argv", [])) + (f"  {detail}" if detail else ""), file=out)
    return EXIT_OK


def _log_run(
    host: Host, argv: list[str], command: str, snap: Snapshot, exit_code: int | None = None
) -> None:
    record = {
        "argv": argv,
        "command": command,
        "platform": _platform_summary(host.platform),
        "esim": snap.location.status.value
        + (f" {snap.location.active.version}" if snap.location.active else ""),
        "tools": {name: s.state.name for name, s in snap.states.items()},
        "exit_code": snap.exit_code if exit_code is None else exit_code,
    }
    _log_event(host, record)


def _log_event(host: Host, record: dict) -> None:
    try:
        ActionLog.for_env(host.env).write(record)
    except OSError as exc:  # a log we cannot write must not hide the answer
        print(f"esimtm: warning: cannot write the action log: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None, host: Host | None = None, out: TextIO | None = None) -> int:
    out = out or sys.stdout
    args_list = sys.argv[1:] if argv is None else list(argv)
    parser = build_parser()
    args = parser.parse_args(args_list)  # exits 2 on a usage error
    if args.command is None:
        parser.print_help(out)
        return EXIT_OK
    host = host or Host.real()
    if host.platform.windows and args.command in WINDOWS_LATER:
        print(
            f"esimtm: `{args.command}` is not available on Windows yet; status, doctor,"
            " verify, plan, install, config, check-updates and log are.",
            file=sys.stderr,
        )
        return EXIT_REFUSED
    if args.command == "log":
        return _cmd_log(args, host, out)

    manifest_label = args.manifest or DEFAULT_MANIFEST.name
    try:
        manifest = load_manifest(args.manifest or DEFAULT_MANIFEST)
    except ManifestError as exc:
        print(f"esimtm: invalid manifest: {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.command == "config" and host.platform.windows:
        from esimtm import windows_config

        code = windows_config.run(args, args_list, host, out)
        _log_event(host, {"argv": args_list, "command": f"config {args.config_command}",
                          "exit_code": code})  # fmt: skip
        return code
    if args.command == "check-updates" and host.platform.windows:
        from esimtm import windows_config

        snap = take_snapshot(manifest, host, with_doctor=False)
        code = windows_config.check_updates(args, host, snap, out)
        _log_event(host, {"argv": args_list, "command": "check-updates", "exit_code": code})
        return code
    if args.command == "config":
        from esimtm import config

        def config_snapshot() -> Snapshot:
            return take_snapshot(manifest, host, with_doctor=False)

        return config.run(args, args_list, host, config_snapshot, out)
    if args.command in ("plan", "install"):
        return _cmd_plan_install(args, args_list, manifest, host, out)
    if args.command == "quarantine":
        from esimtm import quarantine

        code = quarantine.run(args, host, out)
        _log_event(host, {"argv": args_list, "command": f"quarantine {args.quarantine_command}",
                          "exit_code": code})  # fmt: skip
        return code

    if args.command in ("check-updates", "update"):
        from esimtm import updates

        def update_snapshot() -> Snapshot:
            return take_snapshot(manifest, host, with_doctor=False)

        return updates.run(args, args_list, manifest, host, update_snapshot, out)

    snap = take_snapshot(manifest, host, with_doctor=args.command == "doctor")
    if args.command == "verify":
        return _cmd_verify(args, args_list, manifest, host, out)
    if args.command == "status" and args.gui and not args.deep:
        print("esimtm: --gui needs --deep (status --deep --gui)", file=sys.stderr)
        return EXIT_USAGE
    if args.command == "status" and args.deep:
        run_deep_checks(snap, host, optional=("kicad-gui",) if args.gui else ())
    if args.json:
        print(json.dumps(snapshot_json(snap, args.command, manifest_label), indent=2,
                         sort_keys=True), file=out)  # fmt: skip
    else:
        for note in snap.notes:
            print(f"note: {note}", file=sys.stderr)
        render = render_doctor if args.command == "doctor" else render_status
        out.write(render(snap, host.columns, host.color))
    _log_run(host, args_list, args.command, snap)
    return snap.exit_code


def _cmd_plan_install(args, args_list, manifest: Manifest, host: Host, out: TextIO) -> int:
    from dataclasses import replace

    from esimtm import installer  # imported here: the status path does not need it

    if host.platform.windows and getattr(args, "esim_home", None):
        host = replace(host, esim_home=args.esim_home)

    def snapshot() -> Snapshot:
        return take_snapshot(manifest, host, with_doctor=False)

    if args.command == "plan":
        snap = snapshot()
        code = installer.cmd_plan(args, manifest, host, snap, out)
        _log_run(host, args_list, "plan", snap, code)
        return code
    code, after = installer.cmd_install(
        args, manifest, host, snapshot, out, lambda s: render_status(s, host.columns, host.color)
    )
    if after is not None:
        _log_run(host, args_list, "install", after, code)
    else:
        _log_event(host, {"argv": args_list, "command": "install", "exit_code": code})
    return code


def _cmd_verify(args, args_list, manifest: Manifest, host: Host, out: TextIO) -> int:
    from esimtm import verify

    snap = take_snapshot(manifest, host, with_doctor=False)
    tools = manifest.profiles[args.profile] if args.profile else None
    gui = ("kicad-gui",) if args.gui and (tools is None or "kicad" in tools) else ()
    results = _run_checks(snap, host, tools, gui)
    failed = [r for r in results if r.ran and not r.ok]
    # a check that did not run because its tool is missing; not one that does not apply
    # (Windows: esimtm.windows_verify reports those with ran=False and a reason)
    missing = [r for r in results if not r.ran and args.profile
               and not snap.observations[r.tool].present]  # fmt: skip
    code = EXIT_PROBLEMS if failed or missing else EXIT_OK
    if args.json:
        doc = {"schema_version": SCHEMA_VERSION, "command": "verify", "profile": args.profile,
               "checks": [verify.check_json(r) for r in results], "exit_code": code}  # fmt: skip
        print(json.dumps(doc, indent=2, sort_keys=True), file=out)
    else:
        out.write(verify.render_checks(results, host.columns))
        passed = sum(1 for r in results if r.ok)
        out.write(f"\n{passed} of {len(results)} checks passed.\n")
    snap.checks = results
    snap.states = verify.apply_checks(snap.states, results)
    _log_run(host, args_list, "verify", snap, code)
    return code
