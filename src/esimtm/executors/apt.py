"""Run the apt side of a plan: update once, add a PPA, purge, install.

Every command is built by the planner (``planner.APT``): ``sudo env
DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get -o
DPkg::Lock::Timeout=120 ...``. ``env`` is needed because sudo drops
DEBIAN_FRONTEND from the environment (Phase 1: debconf then read the
installer's stdin). The lock timeout makes apt itself wait up to 120 s for
another apt or dpkg; after that the step fails with a clear message.

``apt-get update`` runs once per esimtm run, before the first install.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from esimtm.executors import ExecError
from esimtm.planner import APT, APT_UPDATE, Action, apt_install
from esimtm.runner import FakeRunner, Result, Runner

APT_TIMEOUT = 3600.0  # a KiCad install downloads hundreds of MB
LOCK_WORDS = ("Could not get lock", "Unable to acquire the dpkg frontend lock")


class Apt:
    def __init__(
        self,
        runner: Runner | FakeRunner,
        emit: Callable[[str], None] = lambda line: None,
        timeout: float = APT_TIMEOUT,
    ):
        self.runner = runner
        self.emit = emit
        self.timeout = timeout
        self.updated = False

    def run(self, argv: Sequence[str]) -> Result:
        res = self.runner.stream(argv, self.emit, timeout=self.timeout)
        if res.ok:
            return res
        if res.timed_out:
            raise ExecError(f"timed out after {self.timeout:.0f} s", argv, res)
        if any(w in res.output for w in LOCK_WORDS):
            raise ExecError(
                "another apt or dpkg process still held the package lock after 120 s;"
                " wait for it to finish (or reboot), then rerun",
                argv,
                res,
            )
        last = next((ln for ln in reversed(res.output.splitlines()) if ln.strip()), "")
        raise ExecError(f"exit code {res.rc}: {last}", argv, res)

    def update(self) -> None:
        if not self.updated:
            self.run(APT_UPDATE)
            self.updated = True

    def is_apt(self, argv: Sequence[str]) -> bool:
        return tuple(argv[: len(APT)]) == APT

    def execute(self, action: Action) -> None:
        """Run an apt action's commands in order. Installs are preceded by one update."""
        for argv in action.commands:
            if self.is_apt(argv) and "install" in argv[len(APT) :]:
                self.update()
            self.run(argv)
            if argv[:2] == ("sudo", "add-apt-repository"):
                self.updated = False  # the new source needs fresh lists before installing

    def install(self, packages: Sequence[str]) -> None:
        self.update()
        self.run(apt_install(tuple(packages)))
