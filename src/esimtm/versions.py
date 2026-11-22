"""Version parsing and comparison.

Three jobs:
  parse_version   pull a version out of a tool's banner using the manifest's regex
  compare         order plain dotted versions as tools print them (ngspice-45.2, 5.020)
  debian_compare  order Debian package versions exactly like `dpkg --compare-versions`

dev-notes/guides/versions-spec.md gives the rules and dev-notes/guides/versions.md
traces examples step by step. tests/test_versions.py is the specification,
including 5,000 pairs checked against real dpkg.
"""

from __future__ import annotations

import re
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


# --------------------------------------------------------------- parse_version
def parse_version(text: str | None, regex: str) -> Version | _Unknown:
    """Find a version in ``text`` (a tool's stdout+stderr) with the manifest ``regex``.

    Searches the WHOLE text, with ``^`` matching at every line start
    (re.MULTILINE). Reading only the first line is eSim doctor gap G1: GHDL
    names its backend on line 3. Returns ``Version(group 1)``, or ``UNKNOWN``
    when there is no text, no match, or an empty group 1. Never raises.
    """
    if not text:
        return UNKNOWN
    try:
        match = re.search(regex, text, re.MULTILINE)
    except (re.error, TypeError):  # a bad pattern is a manifest bug, not a crash here
        return UNKNOWN
    if match is None or match.lastindex is None or not match.group(1):
        return UNKNOWN
    return Version(match.group(1))


# --------------------------------------------------------------------- compare
# A version as a tool prints it: "<release>[<sep><pre-release>][+build][~packaging]".
#   release      dotted numbers: 45.2, 5.020, 9.0.6. Compared as integers.
#   pre-release  alpha, beta or rc, with an optional number: 9.0~rc1, 9.0-rc1,
#                9.0rc1, 5.0-beta. Sorts BEFORE the release (9.0~rc1 < 9.0).
#                Among themselves: alpha < beta < rc, then by number.
#   build        "+dfsg", "+ds": metadata, ignored.
#   packaging    "~ubuntu24.04.1", "~deb12": a distribution tag, ignored.
# Anything else after the release (" (devel)", "-foo") is ignored too: it is
# not a version difference we can order.
_RELEASE = re.compile(r"\d+(?:\.\d+)*")
_PRE = re.compile(r"[-~._]?(alpha|a|beta|b|rc|pre)\.?(\d*)$", re.IGNORECASE)
_PRE_RANK = {"alpha": 0, "a": 0, "beta": 1, "b": 1, "pre": 2, "rc": 2}
_PACKAGING = re.compile(r"~(?:ubuntu|deb|bpo)", re.IGNORECASE)
_FINAL = (3, 0)  # ranks above every pre-release: a release beats its own rc


def _compare_key(version: str) -> tuple[tuple[int, ...], tuple[int, int]]:
    """(release numbers, pre-release rank) for one version string."""
    text = version.strip()
    text = _PACKAGING.split(text, maxsplit=1)[0]  # drop "~ubuntu24.04.1"
    text = text.split("+", 1)[0]  # drop "+dfsg"
    match = _RELEASE.match(text)
    if not match:
        return (), _FINAL
    numbers = tuple(int(part) for part in match.group(0).split("."))
    pre = _PRE.match(text[match.end() :])
    if pre:
        return numbers, (_PRE_RANK[pre.group(1).lower()], int(pre.group(2) or 0))
    return numbers, _FINAL


def compare(a: str, b: str) -> int:
    """Order two plain dotted versions as tools print them: -1 if a < b, 0 if equal, 1 if a > b.

    Numeric parts compare as integers (5.020 < 5.028, 9.0.6 < 10.0.0) and
    missing trailing parts count as 0 (9.0 == 9.0.0). "+..." build metadata
    and "~ubuntu..." packaging tags are ignored. A pre-release sorts before
    its release (9.0~rc1 < 9.0), and alpha < beta < rc, then rc1 < rc2.
    """
    (num_a, pre_a), (num_b, pre_b) = _compare_key(a), _compare_key(b)
    width = max(len(num_a), len(num_b))
    num_a += (0,) * (width - len(num_a))  # 9.0 -> 9.0.0 when compared with 9.0.0
    num_b += (0,) * (width - len(num_b))
    key_a, key_b = (num_a, pre_a), (num_b, pre_b)
    return (key_a > key_b) - (key_a < key_b)


# -------------------------------------------------------------- debian_compare
# Debian Policy 5.6.12 "Version": [epoch:]upstream_version[-debian_revision].


def _split_debian(version: str) -> tuple[int, str, str]:
    """Step 1: split into (epoch, upstream, revision).

    The epoch is what comes before the first ":" (0 if there is none). The
    revision is what comes after the LAST "-" ("0" if there is none), so
    1.0 == 1.0-0 and 0:1.0 == 1.0.
    """
    version = version.strip()
    epoch_text, colon, rest = version.partition(":")
    if not colon:
        epoch_text, rest = "0", version
    upstream, dash, revision = rest.rpartition("-")
    if not dash:
        upstream, revision = rest, "0"
    return int(epoch_text or 0), upstream, revision


def _char_order(char: str) -> int:
    """Sort weight of one character in a non-digit run (dpkg's order()).

    "~" first, below even the end of the string (weight 0); then letters
    in ASCII order; then every other character, also in ASCII order, after
    all letters. So 1.0~ < 1.0 < 1.0a < 1.0+.
    """
    if char == "~":
        return -1
    if char.isascii() and char.isalpha():
        return ord(char)
    return ord(char) + 256


def _take(text: str, digits: bool) -> tuple[str, str]:
    """Split ``text`` into its leading run of digits (or of non-digits) and the rest."""
    end = 0
    while end < len(text) and (text[end] in "0123456789") == digits:
        end += 1
    return text[:end], text[end:]


def _compare_text(a: str, b: str) -> int:
    """Compare two non-digit runs character by character; a missing character weighs 0."""
    for i in range(max(len(a), len(b))):
        weight_a = _char_order(a[i]) if i < len(a) else 0
        weight_b = _char_order(b[i]) if i < len(b) else 0
        if weight_a != weight_b:
            return -1 if weight_a < weight_b else 1
    return 0


def _compare_part(a: str, b: str) -> int:
    """Steps 3 and 4: compare an upstream (or revision) string the dpkg way.

    Alternate between a non-digit run (compared with _compare_text) and a
    digit run (compared as a number: "" is 0, "007" == "7"), left to right,
    until one pair differs or both strings are used up.
    """
    while a or b:
        text_a, a = _take(a, digits=False)
        text_b, b = _take(b, digits=False)
        result = _compare_text(text_a, text_b)
        if result:
            return result
        num_a, a = _take(a, digits=True)
        num_b, b = _take(b, digits=True)
        int_a, int_b = int(num_a or 0), int(num_b or 0)
        if int_a != int_b:
            return -1 if int_a < int_b else 1
    return 0


def debian_compare(a: str, b: str) -> int:
    """Order two Debian package versions exactly like ``dpkg --compare-versions``: -1, 0 or 1.

    Step 1 splits each into epoch, upstream and revision. Step 2 compares
    the epochs as integers. Steps 3 and 4 compare the upstreams, then the
    revisions, with the same alternating non-digit / digit rule. The first
    step that differs decides.
    """
    epoch_a, upstream_a, revision_a = _split_debian(a)
    epoch_b, upstream_b, revision_b = _split_debian(b)
    if epoch_a != epoch_b:  # step 2
        return -1 if epoch_a < epoch_b else 1
    return _compare_part(upstream_a, upstream_b) or _compare_part(revision_a, revision_b)
