import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests/corpus.py, tests/version_stub.py

import version_stub  # noqa: E402

from esimtm import classifier  # noqa: E402


@pytest.fixture(autouse=True)
def _version_seam(request, monkeypatch):
    """Tests marked version_stub use tests/version_stub.py until esimtm.versions works (D4)."""
    if request.node.get_closest_marker("version_stub") and not version_stub.real_versions_work():
        monkeypatch.setattr(classifier, "parse_version", version_stub.parse_version)
        monkeypatch.setattr(classifier, "compare_versions", version_stub.compare)
