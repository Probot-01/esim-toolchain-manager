"""Run eSim's own doctor (``src/maker/ToolchainCheck.py``) and keep what it says.

The doctor is eSim's code, not ours, so it is imported from the eSim tree
the locator found, never vendored. The import is isolated: ``<tree>/src`` is
put on ``sys.path`` only for the call, and afterwards ``sys.path`` and
``sys.modules`` are put back exactly as they were (eSim's ``maker`` and
``configuration`` packages must not leak into esimtm). ``HOME`` can be
pointed elsewhere for the call too, since the doctor reads
``~/.nghdl/config.ini`` through ``configuration.paths``.

Each ``Check(key, label, ok, path, detail, hint, flows)`` becomes a
``Finding``. Anything that goes wrong (no tree, an import error, a missing
``run_checks``, an exception inside the doctor) gives an ``Adapter`` result
with ``available=False`` and the reason (ADAPTER_UNAVAILABLE). esimtm then
carries on with its own probes; the doctor is a second opinion only.

Note: running the doctor runs real tools (``ngspice --version`` and so on)
through eSim's own process calls (not esimtm's runner). Tests pass ``patch`` to replace
those before ``run_checks`` is called.
"""

from __future__ import annotations

import importlib
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

ADAPTER_UNAVAILABLE = "ADAPTER_UNAVAILABLE"
MODULE = "maker.ToolchainCheck"

# Report labels (TC:152-339) -> check keys, for reading a saved `esim --doctor` report.
LABEL_KEYS = {
    "ngspice (eSim/nghdl-simulator build)": "ngspice",
    "ngspice code-model dir (lib/ngspice)": "codemodel_dir",
    "ivlng adapter (d_cosim Verilog bridge)": "ivlng",
    "ghdl.cm code model (NGHDL bridge)": "ghdl_cm",
    "iverilog (Icarus Verilog compiler)": "iverilog",
    "vvp (Icarus Verilog runtime)": "vvp",
    "libvvp (dlopen-ed by ngspice ivlng)": "libvvp",
    "Verilator (Verilog -> C++ for NgVeri)": "verilator",
    "make (code-model builds)": "make",
    "gcc (C compiler for code models/ghdlserver)": "gcc",
    "GHDL (VHDL compiler, llvm/gcc backend)": "ghdl",
    "nghdl config (~/.nghdl/config.ini)": "nghdl_config",
    "nghdl release tree (icm build dir)": "nghdl_release",
}
_HEAD = re.compile(r"^\[(OK|MISSING)\] (.+?)\s*$")
_FIELD = re.compile(r"^\s+(path|found|fix)\s*: (.*)$")


@dataclass(frozen=True)
class Finding:
    key: str
    label: str
    ok: bool
    path: str
    detail: str = ""
    hint: str = ""
    flows: tuple[str, ...] = ()


@dataclass(frozen=True)
class Adapter:
    available: bool
    findings: tuple[Finding, ...] = ()
    status: str = "ok"  # "ok" or ADAPTER_UNAVAILABLE
    reason: str = ""
    tree: str | None = None


def _unavailable(reason: str, tree: str | None) -> Adapter:
    return Adapter(False, (), ADAPTER_UNAVAILABLE, reason, tree)


def to_finding(check: object) -> Finding:
    """One ToolchainCheck.Check as a Finding (missing attributes count as empty)."""
    return Finding(
        key=str(check.key),
        label=str(getattr(check, "label", "")),
        ok=bool(check.ok),
        path=str(getattr(check, "path", "") or ""),
        detail=str(getattr(check, "detail", "") or ""),
        hint=str(getattr(check, "hint", "") or ""),
        flows=tuple(getattr(check, "flows", ()) or ()),
    )


def run_doctor(
    tree: str | os.PathLike[str] | None,
    home: str | None = None,
    patch: Callable[[ModuleType], None] | None = None,
    module: str = MODULE,
) -> Adapter:
    """Import ``module`` from ``<tree>/src``, call ``run_checks()``, return its findings."""
    if not tree:
        return _unavailable("no eSim tree found", None)
    src = Path(tree) / "src"
    if not src.is_dir():
        return _unavailable(f"{src} is not a directory", str(tree))
    saved_path = list(sys.path)
    saved_modules = dict(sys.modules)
    saved_home = os.environ.get("HOME")
    try:
        sys.path.insert(0, str(src))
        if home is not None:
            os.environ["HOME"] = home
        mod = importlib.import_module(module)
        if patch is not None:
            patch(mod)
        run_checks = mod.run_checks
        checks = run_checks()
        findings = tuple(to_finding(c) for c in checks)
    except Exception as exc:  # the doctor is someone else's code: never let it stop us
        return _unavailable(f"{type(exc).__name__}: {exc}", str(tree))
    finally:
        sys.path[:] = saved_path
        for name in set(sys.modules) - set(saved_modules):
            del sys.modules[name]
        sys.modules.update(saved_modules)
        if home is not None:
            if saved_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = saved_home
    return Adapter(True, findings, "ok", "", str(tree))


def parse_report(text: str) -> tuple[Finding, ...]:
    """Findings from the text of a saved ``esim --doctor`` report (TC:400-426 layout).

    For reports captured elsewhere (eval/doctor/*.txt). Unknown labels keep
    the label as the key; flows are not printed, so they stay empty.
    """
    findings: list[Finding] = []
    current: dict | None = None

    def flush() -> None:
        if current:
            findings.append(Finding(**current))

    for line in text.splitlines():
        head = _HEAD.match(line)
        if head:
            flush()
            label = head.group(2)
            current = {
                "key": LABEL_KEYS.get(label, label),
                "label": label,
                "ok": head.group(1) == "OK",
                "path": "",
            }
            continue
        field_ = _FIELD.match(line)
        if field_ and current is not None:
            name = {"path": "path", "found": "detail", "fix": "hint"}[field_.group(1)]
            current[name] = field_.group(2)
    flush()
    return tuple(findings)
