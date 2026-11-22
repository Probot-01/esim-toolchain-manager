"""Windows support (D21) on Linux: a fake Windows filesystem and recorded command output.

The layout follows eSim's own Windows packaging (docs/windows-notes.md): the
install tree C:\\FOSSEE\\eSim with tools\\nghdl (eSim's custom ngspice), tools\\ngspice
(the official one), tools\\kicad, library\\bin\\iverilog, python\\ and the optional
tools\\msys64. Version strings are the ones these builds print.
"""

import hashlib
import io
import json
import zipfile
from pathlib import Path, PureWindowsPath

import pytest

from esimtm import cli, windows, windows_config, windows_install
from esimtm.classifier import State
from esimtm.manifest import load_manifest
from esimtm.platform import Support, detect_windows
from esimtm.runner import FakeRunner, Result

M = load_manifest()
ROOT = "C:\\FOSSEE\\eSim"
HOME = "C:\\Users\\saad"


def _n(p: str) -> str:
    return str(PureWindowsPath(p)).lower()


class WinFS:
    """A fake Windows filesystem: case-insensitive, backslash paths."""

    def __init__(self, files: dict[str, str | None]):
        self.files = {_n(k): v for k, v in files.items()}

    def is_file(self, p):
        return bool(p) and _n(p) in self.files

    def is_dir(self, p):
        prefix = _n(p).rstrip("\\") + "\\"
        return any(f.startswith(prefix) for f in self.files)

    def exists(self, p):
        return self.is_file(p) or self.is_dir(p)

    def listdir(self, p):
        prefix = _n(p).rstrip("\\") + "\\"
        names = {f[len(prefix) :].split("\\")[0] for f in self.files if f.startswith(prefix)}
        return tuple(sorted(names)) if names else None

    def read_text(self, p):
        return self.files.get(_n(p)) if self.is_file(p) else None

    def real_path(self, p):
        return None


def run_of(*results):
    r = FakeRunner()
    for argv, rc, out in results:
        r.add(Result(tuple(argv), rc, out, ""))
    return r


def win_platform(admin=False):
    return detect_windows(lambda: "10.0.26200", lambda: "10", lambda: "AMD64", lambda: admin)


NG = f"{ROOT}\\tools\\nghdl\\install_dir\\bin\\ngspice.exe"
NG_OFF = f"{ROOT}\\tools\\ngspice\\bin\\ngspice.exe"
KC = f"{ROOT}\\tools\\kicad\\bin\\kicad-cli.exe"
IV = f"{ROOT}\\library\\bin\\iverilog\\bin\\iverilog.exe"
PY = f"{ROOT}\\python\\python.exe"
MSYS = f"{ROOT}\\tools\\msys64\\mingw64\\bin"


def full_install(**drop):
    files = {
        f"{ROOT}\\src\\frontEnd\\Application.py": "",
        f"{ROOT}\\VERSION": "2.6\n",
        f"{ROOT}\\esim.bat": "",
        NG: None,
        f"{ROOT}\\tools\\nghdl\\install_dir\\lib\\ngspice\\ghdl.cm": None,
        f"{ROOT}\\tools\\nghdl\\install_dir\\lib\\ngspice\\ivlng.dll": None,
        f"{ROOT}\\tools\\nghdl\\install_dir\\lib\\ngspice\\analog.cm": None,
        KC: None,
        IV: None,
        f"{ROOT}\\library\\bin\\iverilog\\bin\\vvp.exe": None,
        f"{ROOT}\\library\\bin\\iverilog\\bin\\libvvp.dll": None,
        PY: None,
        f"{MSYS}\\gcc.exe": None,
        f"{MSYS}\\mingw32-make.exe": None,
        f"{MSYS}\\verilator_bin.exe": None,
        f"{MSYS}\\ghdl.exe": None,
    }
    for k in drop.get("remove", ()):
        files = {f: v for f, v in files.items() if not _n(f).startswith(_n(k))}
    files.update(drop.get("add", {}))
    return WinFS(files)


def full_runner(hdlparse_ok=True, ng=NG):
    return run_of(
        ([ng, "--version"], 0, "******\n** ngspice-45.2 : Circuit level simulation program\n"),
        ([KC, "version"], 0, "9.0.3\n"),
        ([IV, "-V"], 0, "Icarus Verilog version 14.0 (devel) (de415b2)\n"),
        ([PY, "--version"], 0, "Python 3.12.10\n"),
        ([PY, "-c", "import PyQt6.QtWidgets"], 0, ""),
        ([PY, "-c", "import PyQt6.QtSvg"], 0, ""),
        ([PY, "-c", "import PyQt6.Qsci"], 0, ""),
        (
            [PY, "-c", "import hdlparse"],
            0 if hdlparse_ok else 1,
            "" if hdlparse_ok else "ModuleNotFoundError: No module named 'hdlparse'",
        ),
        ([f"{MSYS}\\gcc.exe", "--version"], 0, "gcc.exe (Rev2, Built by MSYS2 project) 14.2.0\n"),
        ([f"{MSYS}\\mingw32-make.exe", "--version"], 0, "GNU Make 4.4.1\n"),
        ([f"{MSYS}\\verilator_bin.exe", "--version"], 0, "Verilator 5.032 2025-01-01\n"),
        ([f"{MSYS}\\ghdl.exe", "--version"], 0, "GHDL 5.0.1 (MSYS2) [Dunoon edition]\n"),
    )


def host_of(fs, run, env=None, admin=False, tmp=None):
    env = {"USERPROFILE": HOME, "PATH": "C:\\Windows\\system32", **(env or {})}
    if tmp is not None:
        env["ESIMTM_HOME"] = str(tmp)
    return cli.Host(fs, run, env, win_platform(admin), width=100)


# ------------------------------------------------------------------ platform
def test_windows_10_and_11_x64_are_install_targets_other_systems_are_not():
    p = win_platform(admin=True)
    assert p.windows and p.support is Support.INSTALL and p.can_install and p.admin
    assert p.os.pretty_name.startswith("Windows 11")
    old = detect_windows(lambda: "6.1.7601", lambda: "7", lambda: "AMD64", lambda: False)
    assert old.support is Support.UNSUPPORTED_PLATFORM and not old.can_install
    arm = detect_windows(lambda: "10.0.26200", lambda: "10", lambda: "ARM64", lambda: False)
    assert not arm.can_install and "x86_64" in arm.install_refusal()


def test_which_applies_pathext_in_path_order():
    fs = WinFS({"C:\\a\\tool.EXE": None, "C:\\b\\tool.bat": None})
    env = {"PATH": "C:\\a;C:\\b", "PATHEXT": ".COM;.EXE;.BAT"}
    assert windows.which(fs, env, "tool") == ["C:\\a\\tool.EXE", "C:\\b\\tool.BAT"] or [
        p.lower() for p in windows.which(fs, env, "tool")
    ] == ["c:\\a\\tool.exe", "c:\\b\\tool.bat"]


def test_locate_prefers_esim_home_then_config_then_default():
    fs = full_install()
    assert windows.locate(fs, {"USERPROFILE": HOME}).active.home.lower() == ROOT.lower()
    other = WinFS(
        {
            "D:\\eSim\\src\\frontEnd\\Application.py": "",
            f"{ROOT}\\src\\frontEnd\\Application.py": "",
        }
    )
    assert (
        windows.locate(other, {"USERPROFILE": HOME, "ESIM_HOME": "D:\\eSim"}).active.home
        == "D:\\eSim"
    )
    assert windows.locate(WinFS({}), {"USERPROFILE": HOME}).active is None


# ------------------------------------------------------------------ status
def test_a_full_install_is_all_ok_and_every_flow_ready(tmp_path):
    snap = windows.take_snapshot(M, host_of(full_install(), full_runner(), tmp=tmp_path))
    assert {n: s.state for n, s in snap.states.items()} == {n: State.OK for n in snap.states}
    assert snap.states["ngspice-nghdl"].evidence.version == "45.2"
    assert snap.states["gcc"].evidence.version == "14.2.0"  # the Windows regex
    assert all(f.ready for f in cli._flows(snap)) and snap.unavailable == {}


def test_a_compact_install_marks_cosim_flows_not_available_not_broken(tmp_path):
    # official ngspice only, Bleyer Icarus without libvvp, no HDL component (windows-notes.md)
    fs = full_install(
        remove=[
            f"{ROOT}\\tools\\nghdl",
            f"{ROOT}\\tools\\msys64",
            f"{ROOT}\\library\\bin\\iverilog\\bin\\libvvp.dll",
        ],
        add={NG_OFF: None, f"{ROOT}\\tools\\ngspice\\lib\\ngspice\\analog.cm": None},
    )
    snap = windows.take_snapshot(M, host_of(fs, full_runner(ng=NG_OFF), tmp=tmp_path))
    assert snap.states["ngspice-nghdl"].state is State.OK
    assert snap.states["iverilog"].state is State.OK
    got = {f.name: f for f in cli._flows(snap)}
    assert got["simulation"].ready and got["verifier"].ready and got["kicad"].ready
    assert not got["dcosim"].ready and "not available on this install" in got["dcosim"].reason
    assert "official ngspice" in got["dcosim"].reason
    assert "HDL-toolchain" in got["ngveri"].reason


def test_a_venv_missing_hdlparse_blocks_ngveri_only(tmp_path):
    snap = windows.take_snapshot(
        M, host_of(full_install(), full_runner(hdlparse_ok=False), tmp=tmp_path)
    )
    assert snap.states["python-pyqt6"].state is State.BROKEN
    got = {f.name for f in cli._flows(snap) if not f.ready}
    assert got == {"ngveri"}


def test_status_json_on_windows_matches_the_schema(tmp_path):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval" / "audit"))
    import json_check

    out = io.StringIO()
    code = cli.main(["--json", "status"], host_of(full_install(), full_runner(), tmp=tmp_path), out)
    doc = json.loads(out.getvalue())
    assert code == 0 and json_check.check("status", doc) == []
    assert doc["platform"]["os_id"] == "windows" and doc["platform"]["support"] == "install"


# ------------------------------------------------------------------ plan and install
def test_plan_downloads_eSims_pins_and_leaves_msys_to_eSims_installer(tmp_path):
    fs = full_install(remove=[f"{ROOT}\\tools\\kicad", f"{ROOT}\\tools\\msys64"])
    host = host_of(fs, full_runner(), tmp=tmp_path)
    snap = windows.take_snapshot(M, host)
    plan = windows_install.make_plan(M, snap, "full", ROOT)
    (kicad,) = [a for a in plan.actions if a.tools == ("kicad",)]
    win = windows_install.load()
    dep = win["_deps"]["kicad_installer"]
    assert kicad.backend == "download" and kicad.cwd == f"{ROOT}\\tools\\kicad"
    assert ("verify sha256", dep.sha256) in kicad.commands
    assert {a.tools[0] for a in plan.held} == {"gcc", "make", "verilator", "ghdl"}
    assert all("HDL-toolchain" in a.reason for a in plan.held)
    none = windows_install.make_plan(M, snap, "analog", None)
    assert not none.actions and "--esim-home" in none.held[0].reason


def test_the_vendored_deps_manifest_is_eSims_own():
    vendored = Path(windows_install.WINDOWS_MANIFEST).parent / "esim-2.6-windows-deps.json"
    data = json.loads(vendored.read_text())
    assert data["ngspice"]["version"] == "45.2" and data["kicad_installer"]["version"] == "9.0.3"
    assert all(len(v["sha256"]) == 64 for k, v in data.items() if not k.startswith("_"))


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _dep(data: bytes, url="https://example.org/x.nupkg", sha=None):
    return windows_install.Dep(
        "python",
        "3.12.10",
        url,
        "x.nupkg",
        sha if sha is not None else hashlib.sha256(data).hexdigest(),
    )


def test_fetch_verifies_sha256_refuses_a_mismatch_and_non_https(tmp_path):
    data = b"payload"
    good = windows_install.fetch(
        _dep(data), tmp_path, print, lambda url, timeout: FakeResponse(data)
    )
    assert good.read_bytes() == data
    with pytest.raises(windows_install.InstallError, match="not eSim's"):
        windows_install.fetch(
            _dep(data, sha="0" * 64), tmp_path / "b", print, lambda url, timeout: FakeResponse(data)
        )
    assert not list((tmp_path / "b").glob("*"))  # nothing kept
    with pytest.raises(windows_install.InstallError, match="non-HTTPS"):
        windows_install.fetch(_dep(data, url="http://x/y"), tmp_path, print)


def _nupkg(with_python=True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("tools/python.exe" if with_python else "tools/other.txt", "x")
        z.writestr("python.nuspec", "x")
    return buf.getvalue()


def _execute(tmp_path, data, monkeypatch, runner=None):
    target = tmp_path / "eSim" / "python"
    action = windows_install.make_plan.__globals__["Action"](
        windows_install.Kind.INSTALL, ("python-pyqt6",), "download", "r", cwd=str(target)
    )
    win = windows_install.load()
    win["_deps"]["python"] = _dep(data)
    win["install"]["python-pyqt6"] = {**win["install"]["python-pyqt6"], "pip": False}
    monkeypatch.setattr(windows_install, "fetch", lambda dep, cache, emit: tmp_path / "x.nupkg")
    (tmp_path / "x.nupkg").write_bytes(data)
    host = host_of(WinFS({}), runner or FakeRunner(), env={"LOCALAPPDATA": str(tmp_path)})
    windows_install.execute(action, host, print, win)
    return target


def test_execute_stages_then_swaps_in(tmp_path, monkeypatch):
    target = _execute(tmp_path, _nupkg(), monkeypatch)
    assert (target / "python.exe").read_text() == "x"
    assert not [p for p in target.parent.iterdir() if "esimtm-stage" in p.name]


def test_a_failed_extract_leaves_the_old_target_untouched(tmp_path, monkeypatch):
    target = tmp_path / "eSim" / "python"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("old")
    with pytest.raises(windows_install.InstallError, match="python.exe is not in"):
        _execute(tmp_path, _nupkg(with_python=False), monkeypatch)
    assert (target / "keep.txt").read_text() == "old"
    assert [p.name for p in target.parent.iterdir()] == ["python"]  # no stage left behind


def test_install_refuses_without_write_access(tmp_path, monkeypatch):
    # os.access is faked: on Windows chmod cannot make a folder read-only
    ro = tmp_path / "ro"
    ro.mkdir()
    monkeypatch.setattr(windows_install.os, "access", lambda path, mode: Path(path) != ro)
    action = windows_install.Action(
        windows_install.Kind.INSTALL, ("kicad",), "download", "r", cwd=str(ro / "tools" / "kicad")
    )
    plan = windows_install.Plan("analog", "windows", ("kicad",), (action,), ())
    why = windows_install.refusal(plan, host_of(WinFS({}), FakeRunner()))
    assert why and "admin" in why
    monkeypatch.setattr(windows_install.os, "access", lambda path, mode: True)
    assert windows_install.refusal(plan, host_of(WinFS({}), FakeRunner())) is None


def test_batch_checks_run_the_official_ngspice_console_twin(tmp_path):
    # the official build's ngspice.exe is the GUI one; ngspice_con.exe prints to stdout
    from esimtm import windows_verify

    con = f"{ROOT}\\tools\\ngspice\\bin\\ngspice_con.exe"
    fs = full_install(remove=[f"{ROOT}\\tools\\nghdl"], add={NG_OFF: None, con: None})
    runner = full_runner(ng=NG_OFF)
    runner.add(Result((con, "--version"), 0, "** ngspice-45.2 : Circuit level simulation\n", ""))
    snap = windows.take_snapshot(M, host_of(fs, runner, tmp=tmp_path))
    assert snap.observations["ngspice-nghdl"].facts["console"] == con
    assert windows_verify._console(snap.observations)["ngspice-nghdl"].binary == con


def test_verify_does_not_count_a_check_that_does_not_apply_as_missing(tmp_path):
    # the Compact install: codemodels does not apply (official ngspice), kicad and ngspice pass
    from esimtm import windows_verify
    from esimtm.verify import CheckResult

    fs = full_install(remove=[f"{ROOT}\\tools\\nghdl"], add={NG_OFF: None})
    host = host_of(fs, full_runner(ng=NG_OFF), tmp=tmp_path)
    fake = [
        CheckResult("ngspice", "ngspice-nghdl", True, "ok"),
        CheckResult("codemodels", "ngspice-nghdl", False, "not available", ran=False),
        CheckResult("kicad", "kicad", True, "ok"),
    ]
    orig = windows_verify.run_checks
    windows_verify.run_checks = lambda *a, **k: fake
    try:
        assert cli.main(["verify", "--profile", "analog"], host, io.StringIO()) == 0
    finally:
        windows_verify.run_checks = orig


# ------------------------------------------------------------------ config and updates
class FakeRegistry(windows_config.Registry):
    def __init__(self, values):
        self.values = dict(values)

    def get_all(self):
        return dict(self.values)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        del self.values[name]


def _args(**kw):
    import argparse

    base = {
        "json": False,
        "config_command": "apply",
        "dry_run": False,
        "yes": True,
        "set": [],
        "id": None,
        "list": False,
    }
    return argparse.Namespace(**{**base, **kw})


def test_config_apply_removes_a_stale_user_override_and_rollback_restores_it(tmp_path):
    fs = full_install()
    reg = FakeRegistry({"ESIM_NGSPICE": "D:\\gone\\ngspice.exe", "OTHER": "x"})
    host = host_of(fs, FakeRunner(), tmp=tmp_path)
    out = io.StringIO()
    assert windows_config.run(_args(config_command="show"), [], host, out, reg) == 1
    assert "eSim skips it silently" in out.getvalue()
    assert windows_config.run(_args(), [], host, io.StringIO(), reg) == 0
    assert reg.values == {"OTHER": "x"}
    assert windows_config.run(_args(config_command="rollback"), [], host, io.StringIO(), reg) == 0
    assert reg.values == {"ESIM_NGSPICE": "D:\\gone\\ngspice.exe", "OTHER": "x"}


def test_config_set_env_is_validated(tmp_path):
    reg = FakeRegistry({})
    host = host_of(full_install(), FakeRunner(), tmp=tmp_path)
    bad = _args(set=["ENV.ESIM_NGSPICE=D:\\nope.exe"])
    assert windows_config.run(bad, [], host, io.StringIO(), reg) == 2 and reg.values == {}
    good = _args(set=[f"ENV.ESIM_NGSPICE={NG}"])
    assert windows_config.run(good, [], host, io.StringIO(), reg) == 0
    assert reg.values == {"ESIM_NGSPICE": NG}


def test_check_updates_compares_with_eSims_pins(tmp_path):
    runner = full_runner()
    runner.add(Result((KC, "version"), 0, "9.0.1\n", ""))  # older than eSim's 9.0.3 pin
    host = host_of(full_install(), runner, tmp=tmp_path)
    snap = windows.take_snapshot(M, host)
    out = io.StringIO()
    code = windows_config.check_updates(_args(json=True), host, snap, out)
    rows = {t["tool"]: t for t in json.loads(out.getvalue())["tools"]}
    assert code == 1 and rows["kicad"]["status"] == "update-available"
    assert (
        rows["ngspice-nghdl"]["status"] == "up-to-date" and rows["gcc"]["status"] == "not-managed"
    )


# ------------------------------------------------------------------ checks
def test_windows_checks_mark_verilator_not_applicable_and_compact_codemodels_skipped(tmp_path):
    from esimtm import windows_verify

    fs = full_install(remove=[f"{ROOT}\\tools\\nghdl"], add={NG_OFF: None})
    snap = windows.take_snapshot(M, host_of(fs, full_runner(ng=NG_OFF), tmp=tmp_path))
    (v,) = windows_verify.run_checks(snap.observations, FakeRunner(), fs, ["verilator"])
    assert not v.ran and "MSYS2" in v.message
    session = windows_verify._Session(FakeRunner(), tmp_path)
    with pytest.raises(windows_verify.NotApplicable, match="not available"):
        windows_verify.check_codemodels_win(session, snap.observations, fs)


def test_doctor_advice_on_windows_is_never_apt(tmp_path):
    out = io.StringIO()
    host = host_of(WinFS({}), FakeRunner(), tmp=tmp_path)
    cli.main(["doctor"], host, out)
    text = out.getvalue()
    assert "Next steps:" in text and "apt" not in text and "install-nghdl.sh" not in text
    assert "HDL-toolchain (MSYS2) component" in text and "esimtm install --profile full" in text


# ------------------------------------------------------------------ downloads (CI: KiCad 403)
class Http:
    """A fake opener: one scripted answer per call (bytes, an HTTP status, or a redirect)."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, req, timeout=None):
        import urllib.error

        self.requests.append(req)
        a = self.answers.pop(0)
        if isinstance(a, int):
            raise urllib.error.HTTPError(
                req.full_url,
                a,
                {403: "Forbidden", 404: "Not Found"}.get(a, "Server Error"),
                {},
                None,
            )
        return FakeResponse(a)


def _kicad(data, mirrors=("https://s3.example.org/k.exe",)):
    sha = hashlib.sha256(data).hexdigest()
    return windows_install.Dep(
        "kicad_installer",
        "9.0.3",
        "https://downloads.example.org/k.exe",
        "k.exe",
        sha,
        tuple(mirrors),
    )


def test_downloads_send_an_honest_user_agent(tmp_path):
    # downloads.kicad.org answers 403 to Python's default "Python-urllib/3.x"
    http = Http(b"x")
    windows_install._download("https://a.example/x", tmp_path / "x", http, lambda s: None)
    ua = http.requests[0].get_header("User-agent")
    assert ua.startswith("esimtm/") and windows_install.REPO in ua


def test_a_403_falls_back_to_a_mirror_whose_sha_matches(tmp_path):
    data = b"kicad"
    http = Http(403, data)
    got = windows_install.fetch(_kicad(data), tmp_path, print, http, lambda s: None)
    assert got.read_bytes() == data
    assert [r.full_url for r in http.requests] == [
        "https://downloads.example.org/k.exe",
        "https://s3.example.org/k.exe",
    ]


def test_a_mirror_with_another_file_is_never_accepted(tmp_path):
    with pytest.raises(windows_install.InstallError, match="not eSim's"):
        windows_install.fetch(
            _kicad(b"kicad"), tmp_path, print, Http(403, b"other"), lambda s: None
        )
    assert not list(tmp_path.glob("k.exe*"))


def test_404_everywhere_is_a_clean_message_not_a_traceback(tmp_path):
    with pytest.raises(windows_install.InstallError) as exc:
        windows_install.fetch(_kicad(b"kicad"), tmp_path, print, Http(404, 404), lambda s: None)
    msg = str(exc.value)
    assert "HTTP 404 Not Found from https://downloads.example.org/k.exe" in msg
    assert "put the file in" in msg  # what the user can do


def test_5xx_is_retried_with_backoff_then_succeeds(tmp_path):
    data, slept = b"kicad", []
    got = windows_install.fetch(
        _kicad(data, ()), tmp_path, print, Http(503, 502, data), slept.append
    )
    assert got.read_bytes() == data and slept == [1, 2]


def test_a_redirect_is_followed_by_the_opener(tmp_path):
    # urllib's opener follows the 302 to the mirror itself; the answer is what counts
    data = b"kicad"
    http = Http(data)
    assert windows_install.fetch(_kicad(data, ()), tmp_path, print, http, lambda s: None).is_file()


def test_the_kicad_mirrors_are_https_and_cited_in_the_manifest():
    dep = windows_install.load()["_deps"]["kicad_installer"]
    assert dep.mirrors and all(m.startswith("https://") for m in dep.mirrors)
    assert all("9.0.3" in m for m in dep.mirrors)


def test_an_unwritable_destination_fails_at_once_without_any_request(tmp_path):
    # a local write error is not a network error: no request, no retry, a clean message
    http, slept = Http(b"x", b"x", b"x"), []
    part = tmp_path / "no-such-dir" / "k.exe.part"
    with pytest.raises(windows_install.InstallError, match="cannot write"):
        windows_install._download("https://a.example/x", part, http, slept.append)
    assert http.requests == [] and slept == []


def test_the_official_ngspice_is_ok_and_its_codemodels_check_does_not_apply(tmp_path):
    # the CI install: official ngspice 45.2 staged in tools\ngspice. Its archive carries an
    # ivlng file but no ghdl.cm; it is eSim's plain-simulation fallback, not a broken tool
    from esimtm import windows_verify

    lib = f"{ROOT}\\tools\\ngspice\\lib\\ngspice"
    fs = full_install(
        remove=[f"{ROOT}\\tools\\nghdl"],
        add={NG_OFF: None, f"{lib}\\analog.cm": None, f"{lib}\\ivlng.dll": None},
    )
    host = host_of(fs, full_runner(ng=NG_OFF), tmp=tmp_path)
    snap = windows.take_snapshot(M, host)
    assert snap.states["ngspice-nghdl"].state is State.OK
    session = windows_verify._Session(FakeRunner(), tmp_path)
    with pytest.raises(windows_verify.NotApplicable, match="official ngspice"):
        windows_verify.check_codemodels_win(session, snap.observations, fs)
    got = {f.name: f for f in cli._flows(snap)}
    assert got["simulation"].ready and got["kicad"].ready
    for name in ("dcosim", "nghdl"):  # not available, and not also "ngspice is BROKEN"
        assert "not available on this install" in got[name].reason
        assert "BROKEN" not in got[name].reason and got[name].blocked_by == ()


def test_eSims_custom_build_without_ghdl_cm_still_fails_the_codemodels_check(tmp_path):
    from esimtm import windows_verify

    fs = full_install(remove=[f"{ROOT}\\tools\\nghdl\\install_dir\\lib\\ngspice\\ghdl.cm"])
    snap = windows.take_snapshot(M, host_of(fs, full_runner(), tmp=tmp_path))
    session = windows_verify._Session(FakeRunner(), tmp_path)
    with pytest.raises(windows_verify.CheckFailed, match="no ghdl.cm"):
        windows_verify.check_codemodels_win(session, snap.observations, fs)
