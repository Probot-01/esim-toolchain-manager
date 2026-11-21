"""A STAND-IN for esimtm.versions, used only while that module is unwritten (Saad, D4).

Tests marked ``@pytest.mark.version_stub`` (and Gate 3) need versions parsed
and compared. While ``esimtm.versions`` still raises NotImplementedError,
the classifier's seam (``classifier.parse_version`` /
``classifier.compare_versions``) is pointed here. As soon as the real module
works, ``real_versions_work()`` turns True and the stub is no longer used:
the same tests then run against Saad's code.

Deliberately simple: leading dotted integers only, no pre-release or
Debian rules. Good enough for the tool versions in the corpus.
"""

from __future__ import annotations

import re

from esimtm import versions

_NUM = re.compile(r"\d+(?:\.\d+)*")


def real_versions_work() -> bool:
    try:
        versions.compare("1", "2")
        versions.parse_version("v 1", r"(\d)")
    except NotImplementedError:
        return False
    return True


def parse_version(text, regex):
    m = re.search(regex, text or "", re.MULTILINE)
    if not m or not m.group(1):
        return versions.UNKNOWN
    return versions.Version(m.group(1))


def _key(v: str) -> tuple[int, ...]:
    m = _NUM.match(str(v).strip())
    return tuple(int(p) for p in m.group(0).split(".")) if m else ()


def compare(a, b) -> int:
    ka, kb = _key(a), _key(b)
    width = max(len(ka), len(kb))
    ka, kb = ka + (0,) * (width - len(ka)), kb + (0,) * (width - len(kb))
    return (ka > kb) - (ka < kb)


def install(classifier_module) -> bool:
    """Point the classifier seam at this stub unless the real module works. True if stubbed."""
    if real_versions_work():
        return False
    classifier_module.parse_version = parse_version
    classifier_module.compare_versions = compare
    return True
