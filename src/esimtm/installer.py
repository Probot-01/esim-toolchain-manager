"""``esimtm plan`` and ``esimtm install``: compute a plan, and carry it out.

install, step by step:
  1. refuse (exit 4) on a platform that is not an install target, as root
     without --allow-root, or without a terminal to confirm on unless --yes;
  2. look at the machine (the same snapshot as ``status``) and make the plan;
  3. print it; with --dry-run stop here (exit 0);
  4. ask for confirmation unless --yes;
  5. run the actions in order, logging the start and end of each to the
     action log. After an action with a fallback (GHDL), look again and use
     the fallback if the tool is still not OK, as eSim's installer does
     (install-nghdl.sh:250-258);
  6. on a failed step: stop, roll back this run's config edits, print the
     exact failing command, exit 3;
  7. otherwise look at the machine again and report: exit 0 if every tool in
     the profile is OK now, 1 if not.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import shlex
import sys
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TextIO

from esimtm.log import ActionLog, log_dir
from esimtm.manifest import Manifest
from esimtm.planner import (
    Action,
    Plan,
    make_plan,
    pip_command,
    plan_json,
    render_plan,
    venv_command,
)

if TYPE_CHECKING:  # pragma: no cover
    from esimtm.cli import Host, Snapshot

EXIT_OK, EXIT_PROBLEMS, EXIT_ROLLED_BACK, EXIT_REFUSED = 0, 1, 3, 4
COMMAND_TIMEOUT = 600.0


def build_plan(
    manifest: Manifest, host: Host, snap: Snapshot, profile: str, esim_home,
    quarantine_unowned: bool = False,
) -> Plan:  # fmt: skip
    from dataclasses import replace

    if host.platform.windows:  # eSim's pinned files, staged as eSim stages them (D21)
        from esimtm import windows_install

        root = esim_home or (snap.location.active.home if snap.location.active else None)
        return windows_install.make_plan(manifest, snap, profile, root)
    release = host.platform.os.version_id if host.platform.os else None
    plan = make_plan(
        manifest,
        snap.states,
        snap.observations,
        snap.location,
        profile,
        release,
        host.fs,
        host.runner,
        esim_home,
    )
    writes = esim_writes(host, snap, esim_home)
    if writes:
        plan = replace(plan, config_writes=tuple(c.describe() for c in writes))
    return with_quarantine(plan, host, snap) if quarantine_unowned else plan


def with_quarantine(plan: Plan, host: Host, snap: Snapshot) -> Plan:
    """--quarantine-unowned: the manual step for an unowned shadowing file becomes an
    action that moves it aside (esimtm.quarantine), first, so eSim finds the packaged one."""
    from dataclasses import replace

    from esimtm import quarantine
    from esimtm.planner import Kind

    cands = {c.tool: c for c in quarantine.candidates(snap)}
    held = [a for a in plan.held if a.kind is Kind.MANUAL and a.tools[0] in cands]
    if not held:
        return plan
    qdir = quarantine.quarantine_dir(host.env)
    moves = []
    for a in held:
        c = cands[a.tools[0]]
        sudo = not os.access(posixpath.dirname(c.path), os.W_OK)
        moves.append(Action(Kind.QUARANTINE, a.tools, "quarantine", c.why,
                            commands=((*(("sudo",) if sudo else ()), "mv", "--", c.path,
                                       f"{qdir}/<time>/"),),
                            quarantine=c.path, needs_sudo=sudo))  # fmt: skip
    rest = tuple(a for a in plan.held if a not in held)
    return replace(plan, actions=(*moves, *plan.actions), held=rest)


def esim_writes(host: Host, snap: Snapshot, esim_home) -> list:
    """The ~/.esim/config.ini changes install makes, the same ones `config apply` would."""
    from esimtm import config

    if host.platform.windows:  # eSim's Windows bootstrap writes it at every launch (WB:60-75)
        return []
    home = host.env.get("HOME") or "/root"
    if host.fs.real_path(posixpath.join(home, config.FILES["esim"])) is None:
        return []  # a described machine (tests): nothing on disk to write
    return config.esim_config_changes(host.fs, home, snap, esim_home)


def cmd_plan(args: argparse.Namespace, manifest: Manifest, host: Host, snap: Snapshot,
             out: TextIO) -> int:  # fmt: skip
    plan = build_plan(manifest, host, snap, args.profile, args.esim_home,
                      getattr(args, "quarantine_unowned", False))  # fmt: skip
    if args.json:
        doc = {"schema_version": 1, "command": "plan", "plan": plan_json(plan), "exit_code": 0}
        print(json.dumps(doc, indent=2, sort_keys=True), file=out)
    else:
        out.write(render_plan(plan, host.columns))
    return EXIT_OK


def _refusal(args: argparse.Namespace, host: Host) -> str | None:
    p = host.platform
    if not p.can_install:
        return p.install_refusal("install")
    if p.root and not args.allow_root:
        return (
            "refusing to run as root: eSim's files belong in your own home directory"
            " (run as your user; esimtm calls sudo where needed), or pass --allow-root"
        )
    if not args.yes and not args.dry_run and not host.tty:
        return "no terminal to confirm on: rerun with --yes to install without asking"
    return None


class PlanRunner:
    """Carries out a plan. Kept separate so tests can drive it step by step."""

    def __init__(self, host: Host, out: TextIO, snapshot: Callable[[], Snapshot]):
        # imported here: `esimtm plan` never needs the code that changes the machine
        from esimtm.executors.apt import Apt
        from esimtm.executors.config_edit import ConfigEditor
        from esimtm.executors.delegate import Delegate

        self.host, self.out, self.snapshot = host, out, snapshot
        directory = log_dir(host.env)
        self.log = ActionLog(directory)
        self.apt = Apt(host.runner, self.emit)
        self.editor = ConfigEditor(directory / "backups")
        self.delegate = Delegate(host.runner, host.fs, host.env, directory / "logs", self.emit)
        self.ran: list[dict[str, Any]] = []

    def emit(self, line: str) -> None:
        print(f"    | {line}", file=self.out)

    def _run(self, argv: tuple[str, ...]) -> None:
        from esimtm.executors import ExecError

        if self.apt.is_apt(argv):
            self.apt.run(argv)
            return
        res = self.host.runner.stream(argv, self.emit, timeout=COMMAND_TIMEOUT)
        if not res.ok:
            raise ExecError(f"exit code {res.rc}", argv, res)

    def _action(self, action: Action) -> None:
        from esimtm.executors import ExecError

        if action.backend == "download":  # Windows (esimtm.windows_install)
            from esimtm import windows_install

            try:
                windows_install.execute(action, self.host, self.emit)
            except windows_install.InstallError as exc:
                raise ExecError(str(exc)) from None
        elif action.backend == "quarantine":
            from esimtm import quarantine

            cand = quarantine.Candidate(action.tools[0], action.quarantine, "", "", action.reason)
            try:
                quarantine.move(self.host, cand, self.emit)
            except quarantine.QuarantineError as exc:
                raise ExecError(str(exc)) from None
        elif action.backend == "apt":
            self.apt.execute(action)
        elif action.backend == "delegate":
            self.delegate.execute(action)
        elif action.backend == "config":
            backup = self.editor.apply(action.edit)
            self.emit(f"edited {action.edit.path}" + (f" (backup: {backup})" if backup else ""))
            for argv in action.after:
                self._run(argv)
        if action.venv and not self.host.fs.is_executable(f"{action.venv}/bin/python3"):
            self._run(venv_command(action.venv))
        for spec in action.pip:  # eSim's optional pip pins: a failure only warns (IE:862-866)
            res = self.host.runner.stream(pip_command(action.venv, spec), self.emit,
                                          timeout=COMMAND_TIMEOUT)  # fmt: skip
            if not res.ok:
                self.emit(f"warning: pip install {spec} failed (exit {res.rc}); eSim treats it"
                          " as optional, but the flow that needs it will not work")  # fmt: skip
        if action.fallback:
            states = self.snapshot().states
            if any(not states[t].state.healthy for t in action.tools):
                self.emit(f"still not OK; trying {', '.join(action.fallback)}")
                self.apt.install(action.fallback)

    def run(self, plan: Plan):
        """Run every action; the ExecError that stopped it, or None."""
        from esimtm.executors import ExecError

        for i, action in enumerate(plan.actions, 1):
            print(f"[{i}/{len(plan.actions)}] {action.kind.value} {', '.join(action.tools)}",
                  file=self.out, flush=True)  # fmt: skip
            start = time.monotonic()
            record = {"event": "action", "n": i, "kind": action.kind.value,
                      "tools": list(action.tools), "backend": action.backend}  # fmt: skip
            self.log.write({**record, "phase": "start", "steps": action.steps()})
            try:
                try:
                    self._action(action)
                except KeyboardInterrupt:  # Ctrl-C: stop like a failed step, and roll back
                    raise ExecError("interrupted (Ctrl-C) during this step") from None
            except ExecError as exc:
                restored = self.editor.rollback()
                self.log.write({**record, "phase": "end", "ok": False, "error": exc.message,
                                "command": list(exc.command),
                                "rolled_back": [str(p) for p in restored]})  # fmt: skip
                self.ran.append({**record, "ok": False, "seconds": time.monotonic() - start})
                exc.rolled_back = restored  # type: ignore[attr-defined]
                return exc
            seconds = round(time.monotonic() - start, 1)
            self.log.write({**record, "phase": "end", "ok": True, "seconds": seconds})
            self.ran.append({**record, "ok": True, "seconds": seconds})
        return None


def cmd_install(
    args: argparse.Namespace,
    manifest: Manifest,
    host: Host,
    snapshot: Callable[[], Snapshot],
    out: TextIO,
    render_after: Callable[[Snapshot], str],
    ask: Callable[[str], str] = input,
) -> tuple[int, Snapshot | None]:
    """Returns (exit code, the snapshot taken after installing, if any)."""
    refusal = _refusal(args, host)
    if refusal:
        print(f"esimtm: {refusal}", file=sys.stderr)
        return EXIT_REFUSED, None
    before = snapshot()
    plan = build_plan(manifest, host, before, args.profile, args.esim_home,
                      getattr(args, "quarantine_unowned", False))  # fmt: skip
    text = sys.stderr if args.json else out  # with --json, stdout carries only the JSON
    if not args.json:
        out.write(render_plan(plan, host.columns))
    required = plan.required

    def verdict(snap: Snapshot) -> int:
        bad = [t for t in required if not snap.states[t].state.healthy]
        return EXIT_PROBLEMS if bad else EXIT_OK

    def emit_json(doc: dict[str, Any]) -> None:
        if args.json:
            print(json.dumps(doc, indent=2, sort_keys=True), file=out)

    if args.dry_run:
        emit_json({"schema_version": 1, "command": "install", "dry_run": True,
                   "plan": plan_json(plan), "exit_code": EXIT_OK})  # fmt: skip
        return EXIT_OK, None
    if not plan.actions and not plan.config_writes:
        print("\nNothing to install.", file=text)
        code = verdict(before)
        emit_json(_install_doc(plan, None, code, None, before))
        return code, before
    if host.platform.windows:
        from esimtm import windows_install

        why = windows_install.refusal(plan, host)
        if why:
            print(f"esimtm: {why}", file=sys.stderr)
            return EXIT_REFUSED, None
    if not args.yes:
        answer = ask(f"\nRun these {len(plan.actions)} action(s)? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Cancelled; nothing was changed.", file=text)
            return EXIT_REFUSED, None

    print("", file=text)
    runner = PlanRunner(host, text, snapshot)
    failure = runner.run(plan)
    if failure is not None:
        print(f"\nesimtm: install failed: {failure.message}", file=text)
        if failure.command:
            print(f"  failing command: {shlex.join(failure.command)}", file=text)
        restored = getattr(failure, "rolled_back", [])
        if restored:
            print(f"  rolled back: {', '.join(str(p) for p in restored)}", file=text)
        print("  Nothing after this step was run.", file=text)
        emit_json(_install_doc(plan, runner, EXIT_ROLLED_BACK, failure))
        return EXIT_ROLLED_BACK, None

    if plan.config_writes:  # after the actions: eSim's tree and nghdl config now exist
        failure = _write_esim_config(host, snapshot(), args.esim_home, text)
        if failure:
            print(f"\nesimtm: install failed: {failure}", file=text)
            emit_json(_install_doc(plan, runner, EXIT_ROLLED_BACK, None))
            return EXIT_ROLLED_BACK, None

    after = snapshot()
    from esimtm.cli import run_deep_checks  # the use-emulating checks, for the profile's tools

    run_deep_checks(after, host, required)
    code = verdict(after)
    emit_json(_install_doc(plan, runner, code, None, after))
    if not args.json:
        out.write("\nAfter installing:\n\n" + render_after(after))
    return code, after


def _write_esim_config(host: Host, snap: Snapshot, esim_home, text: TextIO) -> str | None:
    """Write ~/.esim/config.ini like `config apply`; the error, or None."""
    from esimtm import config

    changes = esim_writes(host, snap, esim_home)
    if not changes:
        return None
    try:
        saved = config.write_changes(
            host.fs, host.env, changes, "before install wrote ~/.esim/config.ini"
        )
    except OSError as exc:
        return f"writing ~/.esim/config.ini failed ({exc}); it was restored"
    print(f"\nWrote ~/.esim/config.ini (snapshot {saved.id};"
          f" undo: esimtm config rollback {saved.id}):", file=text)  # fmt: skip
    for c in changes:
        print(f"  {c.describe()}", file=text)
    ActionLog(log_dir(host.env)).write({"event": "config", "file": "esim",
                                        "changes": [c.describe() for c in changes],
                                        "snapshot": saved.id})  # fmt: skip
    return None


def _install_doc(plan, runner, code, failure, after=None) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "command": "install",
        "dry_run": False,
        "plan": plan_json(plan),
        "ran": runner.ran if runner else [],
        "failed": (
            {"message": failure.message, "command": list(failure.command)} if failure else None
        ),
        "after": {n: s.state.name for n, s in after.states.items()} if after else None,
        "exit_code": code,
    }
