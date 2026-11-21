"""Executors: the only code that changes the machine.

  apt.py          apt-get update / install / purge, the KiCad PPA (needs sudo)
  delegate.py     eSim's own nghdl/install-nghdl.sh, run as the user
  config_edit.py  one-key edits of eSim's ini files, backed up and reversible

Each raises ``ExecError`` with the exact failing command when a step fails,
so the install flow (esimtm.installer) can stop, roll back and report.
"""

from __future__ import annotations

import shlex
from collections.abc import Sequence

from esimtm.runner import Result


class ExecError(Exception):
    """A step failed. ``command`` is the exact argv; ``result`` its outcome, if it ran."""

    def __init__(self, message: str, command: Sequence[str] = (), result: Result | None = None):
        self.message = message
        self.command = tuple(command)
        self.result = result
        super().__init__(message)

    @property
    def command_line(self) -> str:
        return shlex.join(self.command) if self.command else ""
