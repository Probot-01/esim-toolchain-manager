"""Load and validate a tool manifest (manifests/esim-2.6.toml).

Bad data must fail at load time, with the tool and key named, never halfway
through an install. ``load_manifest`` returns frozen dataclasses. Every
mapping inside is read-only, so nothing downstream can change the manifest
by accident.

Checks, in order:
  1. TOML parses; ``schema``, ``esim`` and ``tools`` exist; ``schema`` is 0
  2. ``esim`` has version, commit and ubuntu_supported
  3. each tool has its required keys, with the right types
  4. install_backend is one esimtm knows
  5. every ``*_regex`` compiles and has a group 1 (the version)
  6. ``limit_sources`` exists, and each value is "esim" or "esimtm-choice"
  7. min_version <= tested_max < too_new_from (per release, when min is a table)
  8. depends_on / backend_depends name tools that exist
  9. no dependency cycles (Kahn's algorithm). The order found is the install order.
 10. ``profiles`` and ``flows`` (optional) name non-empty lists of tools that exist
"""

from __future__ import annotations

import re
import tomllib
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from esimtm.versions import compare

SCHEMA = 0
DEFAULT_MANIFEST = Path(__file__).resolve().parents[2] / "manifests" / "esim-2.6.toml"

INSTALL_BACKENDS = frozenset({"apt", "delegate", "manual"})
LIMIT_SOURCES = frozenset({"esim", "esimtm-choice"})
ESIM_REQUIRED = ("version", "commit", "ubuntu_supported")
TOOL_REQUIRED: dict[str, type | tuple[type, ...]] = {
    "description": str,
    "binaries": list,
    "version_cmd": list,
    "version_regex": str,
    "install_backend": str,
    "depends_on": list,
    "limit_sources": dict,
}
NO_VERSION = "none"


class ManifestError(ValueError):
    """The manifest is invalid. ``tool`` and ``key`` say where (either may be None)."""

    def __init__(self, message: str, tool: str | None = None, key: str | None = None):
        self.tool, self.key, self.message = tool, key, message
        where = ".".join(p for p in ("tools" if tool else None, tool, key) if p)
        super().__init__(f"{where}: {message}" if where else message)


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


@dataclass(frozen=True)
class EsimInfo:
    version: str
    commit: str
    ubuntu_supported: tuple[str, ...]
    ubuntu_detect_only: tuple[str, ...]
    ubuntu_unsupported: tuple[str, ...]
    raw: Mapping[str, Any]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    binaries: tuple[str, ...]
    version_cmd: tuple[str, ...]
    version_regex: str
    install_backend: str
    depends_on: tuple[str, ...]
    limit_sources: Mapping[str, str]
    check: str
    min_version: str | Mapping[str, str] | None
    tested_max: str | None
    too_new_from: str | None
    raw: Mapping[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        """Any other manifest key for this tool (e.g. backend_regex), read-only."""
        return self.raw.get(key, default)


@dataclass(frozen=True)
class Manifest:
    schema: int
    esim: EsimInfo
    tools: Mapping[str, Tool]
    install_order: tuple[str, ...]
    source: str
    # default_factory: Python 3.11 refuses an unhashable default such as a mappingproxy
    profiles: Mapping[str, tuple[str, ...]] = field(default_factory=lambda: MappingProxyType({}))
    flows: Mapping[str, tuple[str, ...]] = field(default_factory=lambda: MappingProxyType({}))


def _cut(version: str, width: int) -> str:
    """The first ``width`` dotted numbers of ``version`` ("45.2.1", 1 -> "45")."""
    m = re.match(r"\d+(?:\.\d+)*", version.strip())
    return ".".join(m.group(0).split(".")[:width]) if m else version


def _tested_below(tested: str, other: str) -> bool:
    """Is tested_max strictly below ``other``? "45.x" stands for the whole 45 series."""
    if tested.endswith(".x"):
        base = tested[:-2]
        return compare(base, _cut(other, base.count(".") + 1)) < 0
    return compare(tested, other) < 0


def _check_type(value: Any, expected: type | tuple[type, ...], tool: str, key: str) -> None:
    if not isinstance(value, expected):
        name = (
            expected.__name__
            if isinstance(expected, type)
            else "/".join(t.__name__ for t in expected)
        )
        raise ManifestError(f"must be a {name}, got {type(value).__name__}", tool, key)


def _check_regexes(name: str, table: Mapping[str, Any]) -> None:
    for key, value in table.items():
        if not key.endswith("_regex"):
            continue
        _check_type(value, str, name, key)
        try:
            compiled = re.compile(value)
        except re.error as exc:
            raise ManifestError(f"regex does not compile: {exc}", name, key) from None
        if compiled.groups < 1:
            raise ManifestError("regex needs a group 1 (the version)", name, key)


def _check_limits(name: str, table: Mapping[str, Any]) -> None:
    tested = table.get("tested_max")
    too_new = table.get("too_new_from")
    if not isinstance(tested, str):
        return
    minimum = table.get("min_version")
    mins = minimum.items() if isinstance(minimum, Mapping) else [(None, minimum)]
    for release, value in mins:
        if not isinstance(value, str) or value == NO_VERSION:
            continue
        if _tested_below(tested, value):
            label = f"min_version[{release}]" if release else "min_version"
            raise ManifestError(f"{value} is above tested_max {tested}", name, label)
    if isinstance(too_new, str) and not _tested_below(tested, too_new):
        raise ManifestError(f"{too_new} must be above tested_max {tested}", name, "too_new_from")


def _tool(name: str, table: Any) -> Tool:
    if not isinstance(table, Mapping):
        raise ManifestError("must be a table", name)
    for key, expected in TOOL_REQUIRED.items():
        if key not in table:
            raise ManifestError("required key missing", name, key)
        _check_type(table[key], expected, name, key)
    for key in ("binaries", "version_cmd"):
        if not table[key] or not all(isinstance(x, str) and x for x in table[key]):
            raise ManifestError("must be a non-empty list of strings", name, key)
    if not all(isinstance(x, str) for x in table["depends_on"]):
        raise ManifestError("must be a list of tool names", name, "depends_on")
    if table["install_backend"] not in INSTALL_BACKENDS:
        raise ManifestError(
            f"unknown backend {table['install_backend']!r} "
            f"(expected one of {sorted(INSTALL_BACKENDS)})",
            name,
            "install_backend",
        )
    _check_regexes(name, table)
    sources = table["limit_sources"]
    if not sources:
        raise ManifestError("must say who set each limit", name, "limit_sources")
    for key, value in sources.items():
        if value not in LIMIT_SOURCES:
            raise ManifestError(
                f"{value!r} is not one of {sorted(LIMIT_SOURCES)}", name, f"limit_sources.{key}"
            )
    _check_limits(name, table)
    frozen = _freeze(table)
    return Tool(
        name=name,
        description=table["description"],
        binaries=tuple(table["binaries"]),
        version_cmd=tuple(table["version_cmd"]),
        version_regex=table["version_regex"],
        install_backend=table["install_backend"],
        depends_on=tuple(table["depends_on"]),
        limit_sources=frozen["limit_sources"],
        check=table.get("check", "version"),
        min_version=frozen.get("min_version"),
        tested_max=table.get("tested_max"),
        too_new_from=table.get("too_new_from"),
        raw=frozen,
    )


def _dependencies(tool: Tool) -> list[tuple[str, str]]:
    deps = [("depends_on", d) for d in tool.depends_on]
    backend = tool.get("backend_depends") or {}
    deps += [(f"backend_depends.{b}", d) for b, names in backend.items() for d in names]
    return deps


def _install_order(tools: Mapping[str, Tool]) -> tuple[str, ...]:
    """Kahn's algorithm: dependencies first. Raises ManifestError on a cycle."""
    for tool in tools.values():
        for key, dep in _dependencies(tool):
            if dep not in tools:
                raise ManifestError(f"unknown tool {dep!r}", tool.name, key)
    needs = {name: {d for _, d in _dependencies(t)} for name, t in tools.items()}
    users: dict[str, set[str]] = {name: set() for name in tools}
    for name, deps in needs.items():
        for dep in deps:
            users[dep].add(name)
    ready = deque(sorted(n for n, deps in needs.items() if not deps))
    order: list[str] = []
    remaining = {n: len(d) for n, d in needs.items()}
    while ready:
        name = ready.popleft()
        order.append(name)
        for user in sorted(users[name]):
            remaining[user] -= 1
            if remaining[user] == 0:
                ready.append(user)
    if len(order) != len(tools):
        stuck = sorted(n for n in tools if n not in order)
        raise ManifestError(f"dependency cycle among {stuck}", stuck[0], "depends_on")
    return tuple(order)


def loads(text: str, source: str = "<string>") -> Manifest:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ManifestError(f"{source} is not valid TOML: {exc}") from None
    for key in ("schema", "esim", "tools"):
        if key not in data:
            raise ManifestError(f"top-level key {key!r} missing")
    if data["schema"] != SCHEMA:
        raise ManifestError(f"schema {data['schema']!r} not supported (expected {SCHEMA})")
    esim = data["esim"]
    if not isinstance(esim, Mapping):
        raise ManifestError("[esim] must be a table")
    for key in ESIM_REQUIRED:
        if key not in esim:
            raise ManifestError(f"esim.{key} missing")
    if not isinstance(data["tools"], Mapping) or not data["tools"]:
        raise ManifestError("[tools] must be a non-empty table")
    tools = {name: _tool(name, table) for name, table in data["tools"].items()}
    info = EsimInfo(
        version=str(esim["version"]),
        commit=str(esim["commit"]),
        ubuntu_supported=tuple(esim["ubuntu_supported"]),
        ubuntu_detect_only=tuple(esim.get("ubuntu_detect_only", ())),
        ubuntu_unsupported=tuple(esim.get("ubuntu_unsupported", ())),
        raw=_freeze(esim),
    )
    order = _install_order(tools)
    return Manifest(
        SCHEMA, info, MappingProxyType(tools), order, source,
        _tool_lists(data, tools, "profiles"), _tool_lists(data, tools, "flows"),
    )  # fmt: skip


def _tool_lists(
    data: Mapping[str, Any], tools: Mapping[str, Tool], table: str
) -> Mapping[str, tuple[str, ...]]:
    """A table of name -> non-empty list of known tools ([profiles], [flows])."""
    raw = data.get(table, {})
    if not isinstance(raw, Mapping):
        raise ManifestError(f"[{table}] must be a table")
    out = {}
    for name, members in raw.items():
        if not isinstance(members, list) or not members:
            raise ManifestError(f"{table}.{name} must be a non-empty list of tools")
        unknown = [m for m in members if not isinstance(m, str) or m.partition(":")[0] not in tools]
        if unknown:
            raise ManifestError(f"{table}.{name} names unknown tool(s) {unknown}")
        out[name] = tuple(members)
    return MappingProxyType(out)


def load_manifest(path: str | Path = DEFAULT_MANIFEST) -> Manifest:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ManifestError(f"cannot read {path}: {exc.strerror or exc}") from None
    return loads(text, str(path))
