"""doctor_adapter: eSim's ToolchainCheck imported from a tree, isolated, mapped to Findings."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from esimtm.doctor_adapter import (
    ADAPTER_UNAVAILABLE,
    Finding,
    parse_report,
    run_doctor,
    to_finding,
)

ESIM_REF = Path.home() / "refs" / "eSim"
REPO = Path(__file__).resolve().parent.parent
# TC:374-388 on Linux (no MSYS checks)
DOCTOR_KEYS = [
    "ngspice", "codemodel_dir", "ivlng", "ghdl_cm", "iverilog", "vvp", "libvvp",
    "verilator", "make", "gcc", "ghdl", "nghdl_config", "nghdl_release",
]  # fmt: skip

needs_esim = pytest.mark.skipif(
    not (ESIM_REF / "src" / "maker" / "ToolchainCheck.py").is_file(),
    reason="needs the pinned eSim checkout at ~/refs/eSim",
)


def fake_tree(tmp_path, body: str) -> Path:
    pkg = tmp_path / "tree" / "src" / "esimtm_fake_maker"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "ToolchainCheck.py").write_text(body)
    return tmp_path / "tree"


def no_tools(mod):
    """Replace every process the doctor would start with an empty answer."""
    mod._run_version = lambda *args, **kwargs: ""


@needs_esim
@pytest.mark.esim_tree
def test_real_toolchaincheck_from_the_pinned_tree(tmp_path):
    before_path, before_mods = list(sys.path), set(sys.modules)
    result = run_doctor(ESIM_REF, home=str(tmp_path), patch=no_tools)
    assert result.available, result.reason
    assert [f.key for f in result.findings] == DOCTOR_KEYS
    cfg = next(f for f in result.findings if f.key == "nghdl_config")
    assert cfg.ok is False and cfg.path == str(tmp_path / ".nghdl" / "config.ini")
    assert all(isinstance(f.flows, tuple) and f.label for f in result.findings)
    # isolation: nothing of eSim's stays importable, HOME is back
    assert sys.path == before_path and "maker" not in sys.modules
    assert set(sys.modules) <= before_mods | {m for m in sys.modules if m.startswith("esimtm")}
    assert os.environ.get("HOME") != str(tmp_path)


def test_stub_module_without_run_checks(tmp_path):
    tree = fake_tree(tmp_path, "x = 1\n")
    result = run_doctor(tree, module="esimtm_fake_maker.ToolchainCheck")
    assert not result.available and result.status == ADAPTER_UNAVAILABLE
    assert result.reason.startswith("AttributeError") and result.tree == str(tree)
    assert "esimtm_fake_maker" not in sys.modules


def test_stub_module_that_works(tmp_path):
    body = (
        "from dataclasses import dataclass, field\n"
        "@dataclass\nclass Check:\n    key: str\n    label: str\n    ok: bool\n    path: str\n"
        "    detail: str = ''\n    hint: str = ''\n"
        "    flows: tuple = field(default_factory=tuple)\n"
        "def run_checks(flow=None):\n"
        "    return [Check('ghdl', 'GHDL', True, '/usr/local/bin/ghdl', 'GHDL 4.1.0', '',"
        " ('nghdl',)), Check('make', 'make', False, 'PATH', hint='install make')]\n"
    )
    tree = fake_tree(tmp_path, body)
    result = run_doctor(tree, module="esimtm_fake_maker.ToolchainCheck")
    assert result.available and result.status == "ok"
    assert result.findings == (
        Finding("ghdl", "GHDL", True, "/usr/local/bin/ghdl", "GHDL 4.1.0", "", ("nghdl",)),
        Finding("make", "make", False, "PATH", "", "install make", ()),
    )


def test_exception_inside_the_doctor(tmp_path):
    tree = fake_tree(tmp_path, "def run_checks():\n    raise RuntimeError('boom')\n")
    result = run_doctor(tree, module="esimtm_fake_maker.ToolchainCheck")
    assert not result.available and result.reason == "RuntimeError: boom"


def test_import_error_and_missing_tree(tmp_path):
    (tmp_path / "src").mkdir()
    assert run_doctor(tmp_path).reason.startswith("ModuleNotFoundError")
    assert run_doctor(None).reason == "no eSim tree found"
    assert "is not a directory" in run_doctor(tmp_path / "nope").reason


def test_home_is_restored_even_when_unset(tmp_path, monkeypatch):
    tree = fake_tree(tmp_path, "import os\ndef run_checks():\n    return []\n")
    monkeypatch.delenv("HOME", raising=False)
    assert run_doctor(tree, home="/x", module="esimtm_fake_maker.ToolchainCheck").available
    assert "HOME" not in os.environ
    monkeypatch.setenv("HOME", "/keep")
    run_doctor(tree, home="/y", module="esimtm_fake_maker.ToolchainCheck")
    assert os.environ["HOME"] == "/keep"


def test_to_finding_tolerates_sparse_objects():
    class Bare:
        key, ok = "x", 0

    assert to_finding(Bare()) == Finding("x", "", False, "")


@pytest.mark.docker
def test_doctor_inside_full_24_04():
    """Run the real doctor, through the adapter, in the full image: every check passes."""
    if not shutil.which("docker"):
        pytest.skip("no docker")
    code = (
        "import json; from esimtm.doctor_adapter import run_doctor;"
        "r = run_doctor('/home/esim/eSim');"
        "print(json.dumps([r.available, r.reason, [[f.key, f.ok] for f in r.findings]]))"
    )
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{REPO}:/esimtm:ro",
            "-e",
            "PYTHONPATH=/esimtm/src",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "esimtm/full-24.04:d86c189",
            "python3",
            "-c",
            code,
        ],  # fmt: skip
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    available, reason, checks = json.loads(proc.stdout.strip().splitlines()[-1])
    assert available, reason
    assert [k for k, _ in checks] == DOCTOR_KEYS and all(ok for _, ok in checks)


def test_parse_saved_reports():
    doctor_dir = REPO / "eval" / "doctor"
    h0 = parse_report((doctor_dir / "H0.txt").read_text())
    assert [f.key for f in h0] == DOCTOR_KEYS and all(f.ok for f in h0)
    ghdl = next(f for f in h0 if f.key == "ghdl")
    assert ghdl.path == "/usr/bin/ghdl" and ghdl.detail.startswith("GHDL 4.1.0")
    f8 = {f.key: f for f in parse_report((doctor_dir / "F8.txt").read_text())}
    assert f8["ngspice"].ok and not f8["ivlng"].ok and "Reinstall" in f8["ivlng"].hint
    odd = parse_report("noise\n[OK] Something new\n        path : /x\n")
    assert odd == (Finding("Something new", "Something new", True, "/x"),)
