"""Version parsing and comparison.

Owner: Saad (decision D4). Only the public interface is defined here; the
function bodies are deliberately unimplemented. docs/versions-guide.md
explains what each function must do, and tests/test_versions.py is the
specification: it is marked xfail until this module is written, and every
xfail should turn into a pass.

Three jobs:
  parse_version   pull a version out of a tool's banner using the manifest's regex
  compare         order plain dotted versions as tools print them (ngspice-45.2, 5.020)
  debian_compare  order Debian package versions exactly like `dpkg --compare-versions`
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Version:
    """A version string found in a banner, e.g. ``Version("45.2")``.

    ``text`` is exactly what the regex's group 1 captured, unchanged.
    """

    text: str

    def __str__(self) -> str:
        return self.text


class _Unknown:
    """The tool answered, but no version could be read from what it printed.

    Distinct from "tool missing": an UNKNOWN_VERSION tool is present. There is
    exactly one instance, ``UNKNOWN``. It is falsy, so ``if v:`` means "we know it".
    """

    _instance: _Unknown | None = None

    def __new__(cls) -> _Unknown:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(self) -> bool:
        return False

    def __repr__(self) -> str:
        return "UNKNOWN"


UNKNOWN = _Unknown()


def parse_version(text: str | None, regex: str) -> Version | _Unknown:
    """Find a version in ``text`` (a tool's stdout+stderr) with the manifest ``regex``.

    Search the whole text (multi-line, as the manifest says: re.search with
    re.MULTILINE), and take group 1 of the first match.
    Return ``Version(group 1)``, or ``UNKNOWN`` when text is None or empty,
    nothing matches, or group 1 is empty. Never raises for any ``text``.
    """
    raise NotImplementedError("versions.parse_version: Saad to implement (D4)")


def compare(a: str, b: str) -> int:
    """Order two plain dotted versions as tools print them: -1 if a < b, 0 if equal, 1 if a > b.

    Rules (see docs/versions-guide.md):
      * numeric components compare as integers, so 5.020 < 5.028 and 9.0.6 < 10.0.0;
        missing trailing components count as 0, so 9.0 == 9.0.0
      * build metadata is ignored for ordering: a "+..." suffix (4.1.0+dfsg)
        and a "~ubuntu..." suffix (9.0.9~ubuntu24.04.1)
      * a pre-release (-rc1, ~rc1, rc1, alpha, beta) sorts BEFORE its release:
        9.0~rc1 < 9.0, and rc1 < rc2
    """
    raise NotImplementedError("versions.compare: Saad to implement (D4)")


def debian_compare(a: str, b: str) -> int:
    """Order two Debian package versions exactly like ``dpkg --compare-versions``.

    -1, 0 or 1. Follows Debian Policy 5.6.12: [epoch:]upstream[-revision],
    epoch numerically, then upstream and revision with the alternating
    non-digit / digit comparison in which ``~`` sorts before everything,
    even the end of the string. tests/data/dpkg_pairs.json holds 5,000 pairs
    with the answers real dpkg gave.
    """
    raise NotImplementedError("versions.debian_compare: Saad to implement (D4)")
