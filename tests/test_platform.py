"""platform.py against real os-release files from each distribution (tests/data/platform)."""

import errno
import shutil
from pathlib import Path

import pytest

from esimtm import platform as plat
from esimtm.platform import Support, detect, is_wsl, parse_os_release, support_for

DATA = Path(__file__).resolve().parent / "data" / "platform"


def make_root(tmp_path, os_release=None, proc_version=None, lib_only=False, lock=False):
    """A fake / with the given os-release and /proc/version files."""
    if os_release:
        target = tmp_path / ("usr/lib/os-release" if lib_only else "etc/os-release")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(DATA / f"{os_release}.os-release", target)
    if proc_version:
        (tmp_path / "proc").mkdir(exist_ok=True)
        shutil.copy(DATA / f"{proc_version}.proc-version", tmp_path / "proc" / "version")
    if lock:
        (tmp_path / "var/lib/dpkg").mkdir(parents=True)
        (tmp_path / "var/lib/dpkg/lock-frontend").write_bytes(b"")
    return tmp_path


def run_detect(root, **kw):
    kw.setdefault("env", {})
    kw.setdefault("geteuid", lambda: 1000)
    kw.setdefault("machine", lambda: "x86_64")
    return detect(root, **kw)


@pytest.mark.parametrize(
    ("name", "os_id", "version", "codename", "support"),
    [
        ("ubuntu-24.04", "ubuntu", "24.04", "noble", Support.INSTALL),
        ("ubuntu-26.04", "ubuntu", "26.04", "resolute", Support.INSTALL),
        ("ubuntu-25.04", "ubuntu", "25.04", "plucky", Support.DETECT_ONLY),
        ("debian-12", "debian", "12", "bookworm", Support.UNSUPPORTED_PLATFORM),
        ("fedora-41", "fedora", "41", "", Support.UNSUPPORTED_PLATFORM),
    ],
)
def test_real_os_release_files(tmp_path, name, os_id, version, codename, support):
    info = run_detect(make_root(tmp_path, name))
    assert info.os.id == os_id and info.os.version_id == version
    assert info.os.version_codename == codename
    assert info.support is support
    assert info.can_install is (support is Support.INSTALL)


def test_ubuntu_id_like_and_pretty_name(tmp_path):
    info = run_detect(make_root(tmp_path, "ubuntu-24.04"))
    assert info.os.id_like == ("debian",)
    assert info.os.pretty_name.startswith("Ubuntu 24.04")


def test_usr_lib_fallback(tmp_path):
    info = run_detect(make_root(tmp_path, "ubuntu-26.04", lib_only=True))
    assert info.os.version_id == "26.04"


def test_no_os_release_is_unsupported(tmp_path):
    info = run_detect(tmp_path)
    assert info.os is None and info.support is Support.UNSUPPORTED_PLATFORM


def test_23_04_is_detect_only():
    assert support_for(parse_os_release('ID=ubuntu\nVERSION_ID="23.04"\n')) is Support.DETECT_ONLY


def test_22_04_and_unknown_ubuntu_are_unsupported():
    for v in ("22.04", "27.04", ""):
        assert support_for(parse_os_release(f'ID=ubuntu\nVERSION_ID="{v}"\n')) is (
            Support.UNSUPPORTED_PLATFORM
        )


def test_support_levels_can_come_from_the_manifest():
    osr = parse_os_release("ID=ubuntu\nVERSION_ID=25.04\n")
    assert support_for(osr, install=("25.04",), detect_only=()) is Support.INSTALL


def test_parse_quoting_comments_and_odd_lines():
    osr = parse_os_release(
        '# comment\n\nNAME=\'Odd Linux\'\nPRETTY_NAME="Odd \\"Quoted\\" Linux"\n'
        'ID=Odd\nBROKEN="unclosed\nNOEQUALS\nID_LIKE="debian ubuntu"\n'
    )
    assert osr.id == "odd"  # lower-cased
    assert osr.pretty_name == 'Odd "Quoted" Linux'
    assert osr.fields["NAME"] == "Odd Linux"
    assert osr.fields["BROKEN"] == "unclosed"
    assert osr.id_like == ("debian", "ubuntu")


@pytest.mark.parametrize(
    ("proc", "expected"),
    [("wsl2", True), ("wsl1", True), ("native-ubuntu", False)],
)
def test_wsl_detection(tmp_path, proc, expected):
    info = run_detect(make_root(tmp_path, "ubuntu-24.04", proc_version=proc))
    assert info.wsl is expected


def test_wsl_detection_without_proc():
    assert is_wsl(None) is False and is_wsl("") is False


def test_root_sudo_user_and_arch(tmp_path):
    root = make_root(tmp_path, "ubuntu-24.04")
    info = run_detect(root, env={"SUDO_USER": "saad"}, geteuid=lambda: 0, machine=lambda: "aarch64")
    assert info.root and info.sudo_user == "saad" and info.arch == "aarch64"
    plain = run_detect(root, env={"SUDO_USER": ""})
    assert not plain.root and plain.sudo_user is None and plain.arch == "x86_64"


def test_dpkg_lock_free(tmp_path):
    info = run_detect(make_root(tmp_path, "ubuntu-24.04", lock=True))
    assert info.dpkg_locked is False


def test_dpkg_lock_held(tmp_path, monkeypatch):
    root = make_root(tmp_path, "ubuntu-24.04", lock=True)

    def busy(fd, op):
        if op & plat.fcntl.LOCK_EX:
            raise OSError(errno.EAGAIN, "Resource temporarily unavailable")

    monkeypatch.setattr(plat.fcntl, "lockf", busy)
    assert run_detect(root).dpkg_locked is True


def test_dpkg_lock_unknown_without_file(tmp_path):
    assert run_detect(make_root(tmp_path, "ubuntu-24.04")).dpkg_locked is None


def test_dpkg_lock_unknown_without_fcntl(tmp_path, monkeypatch):
    root = make_root(tmp_path, "ubuntu-24.04", lock=True)
    monkeypatch.setattr(plat, "fcntl", None)
    assert run_detect(root).dpkg_locked is None


def test_lock_probe_is_injectable(tmp_path):
    seen = []
    run_detect(tmp_path, lock_probe=lambda p: seen.append(p) or True)
    assert seen == [tmp_path / "var/lib/dpkg/lock-frontend"]


def test_detect_defaults_run_on_this_host():
    info = detect()  # reads the real host; only checks it does not crash
    assert isinstance(info.support, Support) and info.arch


def test_install_needs_a_supported_release_and_x86_64(tmp_path):
    info = run_detect(make_root(tmp_path, "ubuntu-24.04"))
    assert info.can_install and info.install_refusal() is None
    arm = run_detect(make_root(tmp_path, "ubuntu-24.04"), machine=lambda: "aarch64")
    assert (
        not arm.can_install and "x86_64 only, and this machine is aarch64" in arm.install_refusal()
    )
    other = run_detect(make_root(tmp_path / "f", "fedora-41"))
    assert "not supported on Fedora" in other.install_refusal("update")
    assert "update is not supported" in other.install_refusal("update")
    assert "not supported on this OS" in run_detect(tmp_path / "none").install_refusal()
