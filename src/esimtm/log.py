"""The action log: one JSON Lines record per esimtm command.

File: ``~/.esim-tm/actions.jsonl``, or ``$ESIMTM_HOME/actions.jsonl`` when
ESIMTM_HOME is set (tests use that). Each line is one JSON object:

  {"ts": "2026-11-21T20:30:00Z", "argv": ["status"], "command": "status",
   "platform": "ubuntu 24.04 x86_64", "esim": "found 2.6",
   "tools": {"ghdl": "WRONG_VARIANT", ...}, "exit_code": 1}

What is logged is chosen field by field: the command line, a platform
summary, the eSim location, each tool's state and the exit code. The
environment is never logged, so no secret in it can leak into the file.

When the file reaches 1 MB it is rotated before the next write:
actions.jsonl -> actions.jsonl.1 -> actions.jsonl.2. So at most 3 files
exist and the oldest is dropped.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FILE_NAME = "actions.jsonl"
MAX_BYTES = 1_000_000
KEEP = 3  # files in total: actions.jsonl, .1, .2


def log_dir(env: Mapping[str, str]) -> Path:
    if env.get("ESIMTM_HOME"):
        return Path(env["ESIMTM_HOME"])
    return Path(env.get("HOME") or Path.home()) / ".esim-tm"


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ActionLog:
    directory: Path
    max_bytes: int = MAX_BYTES
    keep: int = KEEP
    clock: Callable[[], str] = _now

    @classmethod
    def for_env(cls, env: Mapping[str, str], **kw: Any) -> ActionLog:
        return cls(log_dir(env), **kw)

    @property
    def path(self) -> Path:
        return self.directory / FILE_NAME

    def _rotate(self) -> None:
        for i in range(self.keep - 1, 0, -1):
            older = self.path.with_name(f"{FILE_NAME}.{i}")
            newer = self.path if i == 1 else self.path.with_name(f"{FILE_NAME}.{i - 1}")
            if newer.exists():
                os.replace(newer, older)

    def write(self, record: Mapping[str, Any]) -> Path:
        """Append one record (``ts`` is added). Returns the file written."""
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self.path.stat().st_size >= self.max_bytes:
            self._rotate()
        line = json.dumps({"ts": self.clock(), **record}, sort_keys=True, ensure_ascii=False)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        return self.path

    def read(self, tail: int | None = None) -> list[dict[str, Any]]:
        """Records, oldest first, across the rotated files. Unreadable lines are skipped."""
        files = [self.path.with_name(f"{FILE_NAME}.{i}") for i in range(self.keep - 1, 0, -1)]
        records = []
        for path in [*files, self.path]:
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return records[-tail:] if tail else records
