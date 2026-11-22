#!/usr/bin/env python3
# ruff: noqa: E501
"""Check esimtm's --json output against the keys docs/json-schema.md documents.

    python3 eval/audit/json_check.py COMMAND < output.json     # exit 1 and a list of problems

COMMAND is one of: status, doctor, plan, install, verify, log, config, check-updates,
update. Only documented keys and types are checked (a missing or mistyped key
fails); extra keys are reported but allowed, since adding keys does not change
schema_version 1.
"""

from __future__ import annotations

import json
import sys

STR, INT, BOOL, LIST, DICT, NULL = str, int, bool, list, dict, type(None)

TOP = {"schema_version": INT}
SNAP = {
    "command": STR, "esimtm_version": STR, "manifest": DICT, "platform": DICT, "esim": DICT,
    "tools": LIST, "summary": DICT, "notes": LIST, "flows": LIST, "exit_code": INT,
}  # fmt: skip
TOOL = {
    "tool": STR, "state": STR, "healthy": BOOL, "reason": STR, "version": (STR, NULL),
    "path": (STR, NULL), "realpath": (STR, NULL), "package": (STR, NULL),
    "source": (STR, NULL), "facts": DICT, "also": LIST, "next_step": STR,
    "doctor_ok": (BOOL, NULL),
}  # fmt: skip
FLOW = {"flow": STR, "label": STR, "ready": BOOL, "tools": LIST, "blocked_by": LIST, "reason": STR}
CHECK = {"check": STR, "tool": STR, "ok": BOOL, "ran": BOOL, "message": STR, "seconds": (int, float),
         "command": LIST, "rc": (INT, NULL), "tail": STR}  # fmt: skip
PLAN = {"profile": STR, "release": (STR, NULL), "required": LIST, "actions": LIST, "held": LIST,
        "needs_sudo": BOOL, "needs_network": BOOL, "refresh_package_lists": (LIST, NULL)}  # fmt: skip
ACTION = {"kind": STR, "tools": LIST, "backend": STR, "automatic": BOOL, "reason": STR,
          "commands": LIST, "download": STR, "needs_sudo": BOOL, "needs_network": BOOL}  # fmt: skip
STATES = {"BROKEN", "WRONG_VARIANT", "SHADOWED", "MISSING", "UNKNOWN_VERSION", "OUTDATED",
          "TOO_NEW", "OK"}  # fmt: skip


def need(obj: dict, spec: dict, where: str, problems: list[str]) -> None:
    if not isinstance(obj, dict):
        problems.append(f"{where}: not an object")
        return
    for key, typ in spec.items():
        if key not in obj:
            problems.append(f"{where}.{key}: missing")
        elif not isinstance(obj[key], typ) or (typ is INT and isinstance(obj[key], bool)):
            problems.append(f"{where}.{key}: {type(obj[key]).__name__} is not {typ}")


def check(command: str, doc: dict) -> list[str]:
    p: list[str] = []
    need(doc, TOP, "$", p)
    if doc.get("schema_version") != 1:
        p.append("$.schema_version: not 1")
    if command in ("status", "doctor"):
        need(doc, SNAP, "$", p)
        for i, t in enumerate(doc.get("tools", [])):
            need(t, TOOL, f"$.tools[{i}]", p)
            if t.get("state") not in STATES:
                p.append(f"$.tools[{i}].state: unknown {t.get('state')!r}")
        for i, f in enumerate(doc.get("flows", [])):
            need(f, FLOW, f"$.flows[{i}]", p)
        for i, c in enumerate(doc.get("checks", [])):
            need(c, CHECK, f"$.checks[{i}]", p)
        if command == "doctor":
            need(doc.get("doctor", {}), {"available": BOOL, "reason": STR, "findings": LIST,
                                         "disagreements": LIST}, "$.doctor", p)  # fmt: skip
    elif command == "plan":
        need(doc, {"command": STR, "plan": DICT, "exit_code": INT}, "$", p)
        need(doc.get("plan", {}), PLAN, "$.plan", p)
        for i, a in enumerate(doc.get("plan", {}).get("actions", [])):
            need(a, ACTION, f"$.plan.actions[{i}]", p)
    elif command == "install":
        need(doc, {"command": STR, "dry_run": BOOL, "plan": DICT, "exit_code": INT}, "$", p)
        if not doc.get("dry_run"):
            need(doc, {"ran": LIST, "failed": (DICT, NULL), "after": (DICT, NULL)}, "$", p)
    elif command == "verify":
        need(doc, {"command": STR, "checks": LIST, "exit_code": INT}, "$", p)
        for i, c in enumerate(doc.get("checks", [])):
            need(c, CHECK, f"$.checks[{i}]", p)
    elif command == "log":
        need(doc, {"log": STR, "entries": LIST}, "$", p)
    elif command == "config-show":
        need(doc, {"command": STR, "files": LIST, "findings": LIST, "effective": LIST,
                   "snapshots": LIST, "exit_code": INT}, "$", p)  # fmt: skip
        for i, f in enumerate(doc.get("files", [])):
            need(f, {"name": STR, "path": STR, "exists": BOOL, "entries": LIST}, f"$.files[{i}]", p)
    elif command == "config-apply":
        need(doc, {"command": STR, "dry_run": BOOL, "changes": LIST, "snapshot": (STR, NULL),
                   "exit_code": INT}, "$", p)  # fmt: skip
    elif command == "config-rollback":
        need(doc, {"command": STR, "exit_code": INT}, "$", p)
    elif command in ("check-updates", "update"):
        need(doc, {"command": STR, "tools": LIST, "exit_code": INT}, "$", p)
        for i, t in enumerate(doc.get("tools", [])):
            need(t, {"tool": STR, "status": STR, "reason": STR, "packages": LIST},
                 f"$.tools[{i}]", p)  # fmt: skip
    else:
        p.append(f"unknown command {command!r}")
    return p


def main(argv: list[str]) -> int:
    command = argv[0]
    try:
        doc = json.loads(sys.stdin.read())
    except json.JSONDecodeError as exc:
        print(f"not JSON: {exc}")
        return 1
    problems = check(command, doc)
    for line in problems:
        print(line)
    print(f"{command}: {'OK' if not problems else f'{len(problems)} problem(s)'}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
