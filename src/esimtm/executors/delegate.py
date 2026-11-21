"""Run eSim's own installer for the tools only it can build.

eSim's ngspice (the nghdl-simulator build) and its Icarus Verilog with
libvvp come from ``<eSim tree>/nghdl/install-nghdl.sh --install``
(install-eSim.sh:1006-1050 runs the same). esimtm does not rebuild them its
own way: it runs that script, as the user (the script calls sudo itself),
from its own directory.

Before starting: make and gcc must be on PATH, and at least 2 GB must be
free in $HOME (the script's own figure, install-nghdl.sh:133-152). The
script's output goes line by line to a log file under the esimtm log
directory and to the terminal.
"""

from __future__ import annotations

import os
import posixpath
import shlex
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from esimtm.executors import ExecError
from esimtm.hostfs import FakeFS, HostFS
from esimtm.planner import Action
from esimtm.runner import FakeRunner, Runner

MIN_FREE_BYTES = 2_000_000_000
DELEGATE_TIMEOUT = 3 * 3600.0
PREREQUISITES = ("make", "gcc")


def free_bytes(path: str) -> int:
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize


class Delegate:
    def __init__(
        self,
        runner: Runner | FakeRunner,
        fs: HostFS | FakeFS,
        env: Mapping[str, str],
        log_dir: Path,
        emit: Callable[[str], None] = lambda line: None,
        disk_free: Callable[[str], int] = free_bytes,
        clock: Callable[[], str] = lambda: datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"),
        timeout: float = DELEGATE_TIMEOUT,
    ):
        self.runner, self.fs, self.env = runner, fs, env
        self.log_dir = Path(log_dir)
        self.emit, self.disk_free, self.clock, self.timeout = emit, disk_free, clock, timeout
        self.last_log: Path | None = None

    def check_prerequisites(self) -> None:
        path_dirs = [d for d in self.env.get("PATH", "").split(":") if d]
        missing = [
            tool
            for tool in PREREQUISITES
            if not any(self.fs.is_executable(posixpath.join(d, tool)) for d in path_dirs)
        ]
        if missing:
            raise ExecError(f"eSim's installer needs {' and '.join(missing)} on PATH first")
        home = self.env.get("HOME") or "/"
        free = self.disk_free(home)
        if free < MIN_FREE_BYTES:
            raise ExecError(
                f"only {free / 1e9:.1f} GB free in {home}; eSim's simulator build needs 2 GB"
            )

    def execute(self, action: Action) -> None:
        self.check_prerequisites()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.last_log = self.log_dir / f"{self.clock()}-install-nghdl.log"
        with self.last_log.open("w", encoding="utf-8") as fh:

            def line(text: str) -> None:
                fh.write(text + "\n")
                fh.flush()
                self.emit(text)

            for argv in action.commands:
                line(f"$ (in {action.cwd}) {shlex.join(argv)}")
                res = self.runner.stream(argv, line, timeout=self.timeout, cwd=action.cwd)
                if not res.ok:
                    tail = next((ln for ln in reversed(res.output.splitlines()) if ln.strip()), "")
                    raise ExecError(
                        f"eSim's installer failed (exit {res.rc}): {tail}."
                        f" Full output: {self.last_log}",
                        argv,
                        res,
                    )
