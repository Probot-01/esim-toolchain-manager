"""The classifier's version seam (not marked version_stub, so nothing is patched)."""

import pytest

from esimtm import classifier, versions


def test_seam_delegates_to_esimtm_versions(monkeypatch):
    seen = []
    monkeypatch.setattr(versions, "parse_version", lambda t, r: seen.append(("p", t, r)) or "V")
    monkeypatch.setattr(versions, "compare", lambda a, b: seen.append(("c", a, b)) or 1)
    assert classifier.parse_version("text", "re") == "V"
    assert classifier.compare_versions("1", "2") == 1
    assert seen == [("p", "text", "re"), ("c", "1", "2")]


def test_unstubbed_seam_reaches_the_real_module():
    """Until Saad's versions.py lands this raises; afterwards it must answer."""
    import version_stub

    if version_stub.real_versions_work():
        assert classifier.compare_versions("1", "2") == -1
    else:
        with pytest.raises(NotImplementedError):
            classifier.compare_versions("1", "2")
