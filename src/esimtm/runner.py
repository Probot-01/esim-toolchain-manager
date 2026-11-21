"""The one place esimtm starts external programs.

Every probe goes through a runner, so the rest of the package never touches
``subprocess`` directly (a test enforces this). That gives one choke point:

* ``Runner`` really runs a command: an argument list, never a shell string,
  with ``LC_ALL=C`` so tools print untranslated text, a timeout, and bytes
  decoded with ``errors="replace"`` so odd output can never raise.
* ``FakeRunner`` answers from recorded fixtures (``fixtures/<image>/*.json``),
  so checks can be unit-tested offline against real tool output.

Failures to start are folded into ordinary results, the way a shell reports
them: binary not found -> rc 127, not executable -> rc 126, timeout -> rc 124
with ``timed_out=True``.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_TIMEOUT = 20.0
RC_TIMEOUT = 124
RC_NOT_EXECUTABLE = 126
RC_NOT_FOUND = 127


@dataclass(frozen=True)
class Result:
    """What one command did. ``argv`` is the command as given, without a shell."""

    argv: tuple[str, ...]
    rc: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.rc == 0 and not self.timed_out

    @property
    def output(self) -> str:
        """stdout and stderr together. Some tools print their version on stderr (vvp -V)."""
        return self.stdout + self.stderr


class UnknownCommand(LookupError):
    """FakeRunner was asked for a command it has no fixture for."""

    def __init__(self, argv: Sequence[str]):
        self.argv = tuple(argv)
        super().__init__(f"no fixture for command: {list(self.argv)!r}")


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    return data.decode("utf-8", errors="replace")


@dataclass
class Runner:
    """Runs real commands. ``env`` entries are added on top of the process environment."""

    default_timeout: float = DEFAULT_TIMEOUT
    env: Mapping[str, str] = field(default_factory=dict)

    def _environment(self, extra: Mapping[str, str] | None) -> dict[str, str]:
        merged = dict(os.environ)
        merged.update(self.env)
        if extra:
            merged.update(extra)
        merged["LC_ALL"] = "C"
        return merged

    def run(
        self,
        argv: Sequence[str],
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
        cwd: str | os.PathLike[str] | None = None,
    ) -> Result:
        args = tuple(str(a) for a in argv)
        if not args:
            raise ValueError("empty argv")
        limit = self.default_timeout if timeout is None else timeout
        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                timeout=limit,
                env=self._environment(env),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            return Result(args, RC_TIMEOUT, _decode(exc.stdout), _decode(exc.stderr), True)
        except FileNotFoundError:
            return Result(args, RC_NOT_FOUND, "", f"{args[0]}: command not found\n")
        except PermissionError:
            return Result(args, RC_NOT_EXECUTABLE, "", f"{args[0]}: permission denied\n")
        except OSError as exc:  # e.g. exec format error: present but cannot run
            return Result(args, RC_NOT_EXECUTABLE, "", f"{args[0]}: {exc.strerror or exc}\n")
        return Result(args, proc.returncode, _decode(proc.stdout), _decode(proc.stderr))

    def stream(
        self,
        argv: Sequence[str],
        on_line: Callable[[str], None],
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
        cwd: str | os.PathLike[str] | None = None,
    ) -> Result:
        """Run a long command, passing each output line (stdout and stderr merged) to
        ``on_line`` as it arrives. The Result's stdout holds the whole output."""
        args = tuple(str(a) for a in argv)
        if not args:
            raise ValueError("empty argv")
        limit = self.default_timeout if timeout is None else timeout
        try:
            proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=self._environment(env),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                shell=False,
            )
        except FileNotFoundError:
            return Result(args, RC_NOT_FOUND, "", f"{args[0]}: command not found\n")
        except OSError as exc:
            return Result(args, RC_NOT_EXECUTABLE, "", f"{args[0]}: {exc.strerror or exc}\n")
        timed_out = threading.Event()

        def kill() -> None:
            timed_out.set()
            proc.kill()

        timer = threading.Timer(limit, kill)
        timer.start()
        lines: list[str] = []
        try:
            assert proc.stdout is not None
            for raw in proc.stdout:
                line = _decode(raw)
                lines.append(line)
                on_line(line.rstrip("\n"))
            proc.wait()
        finally:
            timer.cancel()
        if timed_out.is_set():
            return Result(args, RC_TIMEOUT, "".join(lines), "", True)
        return Result(args, proc.returncode, "".join(lines), "")


def load_fixture(path: str | os.PathLike[str]) -> Result:
    """One fixture file ({argv, rc, stdout, stderr}) as a Result."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Result(
        tuple(data["argv"]),
        int(data["rc"]),
        data.get("stdout", ""),
        data.get("stderr", ""),
        bool(data.get("timed_out", False)),
    )


def load_fixture_dir(directory: str | os.PathLike[str]) -> dict[tuple[str, ...], Result]:
    """Every fixture in one directory (e.g. fixtures/full-24.04), keyed by argv."""
    results: dict[tuple[str, ...], Result] = {}
    for path in sorted(Path(directory).glob("*.json")):
        result = load_fixture(path)
        results[result.argv] = result
    return results


class FakeRunner:
    """Answers commands from fixtures instead of running them.

    Unknown commands raise ``UnknownCommand`` rather than pretending to be a
    missing binary: a check that asks for something no fixture covers is a test
    bug, and failing loudly keeps it from passing by accident. ``calls`` records
    every argv asked for, in order.
    """

    def __init__(self, results: Mapping[Sequence[str], Result] | None = None):
        self._results: dict[tuple[str, ...], Result] = {}
        self.calls: list[tuple[str, ...]] = []
        for argv, result in (results or {}).items():
            self.add(result, argv)

    @classmethod
    def from_fixtures(cls, *directories: str | os.PathLike[str]) -> FakeRunner:
        """Load fixture directories; a later directory overrides an earlier one."""
        fake = cls()
        for directory in directories:
            for result in load_fixture_dir(directory).values():
                fake.add(result)
        return fake

    def add(self, result: Result, argv: Iterable[str] | None = None) -> None:
        key = tuple(argv) if argv is not None else result.argv
        self._results[key] = result

    def run(
        self,
        argv: Sequence[str],
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
        cwd: str | os.PathLike[str] | None = None,
    ) -> Result:
        key = tuple(str(a) for a in argv)
        self.calls.append(key)
        try:
            return self._results[key]
        except KeyError:
            raise UnknownCommand(key) from None

    def stream(
        self,
        argv: Sequence[str],
        on_line: Callable[[str], None],
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
        cwd: str | os.PathLike[str] | None = None,
    ) -> Result:
        """Like run(), then replays the recorded output line by line."""
        result = self.run(argv, timeout, env, cwd)
        for line in result.output.splitlines():
            on_line(line)
        return result
