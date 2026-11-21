"""The classifier reaches esimtm.versions only through its two seam functions."""

from esimtm import classifier, versions


def test_seam_delegates_to_esimtm_versions(monkeypatch):
    seen = []
    monkeypatch.setattr(versions, "parse_version", lambda t, r: seen.append(("p", t, r)) or "V")
    monkeypatch.setattr(versions, "compare", lambda a, b: seen.append(("c", a, b)) or 1)
    assert classifier.parse_version("text", "re") == "V"
    assert classifier.compare_versions("1", "2") == 1
    assert seen == [("p", "text", "re"), ("c", "1", "2")]


def test_seam_uses_the_real_module():
    assert classifier.compare_versions("45.2", "46") == -1
    assert str(classifier.parse_version("** ngspice-45 : x", r"ngspice-(\d+)")) == "45"
