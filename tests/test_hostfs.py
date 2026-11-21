"""hostfs: FakeFS behaves like the real filesystem for what the probes ask; elf_intact."""

import os
import struct

from esimtm.hostfs import FakeFS, HostFS, elf_intact, glob_names


def elf64(shoff: int, shnum: int = 10, shentsize: int = 64, size: int | None = None) -> bytes:
    head = bytearray(64)
    head[0:4] = b"\x7fELF"
    head[4], head[5] = 2, 1  # 64-bit, little-endian
    head[40:48] = struct.pack("<Q", shoff)
    head[58:60] = struct.pack("<H", shentsize)
    head[60:62] = struct.pack("<H", shnum)
    total = size if size is not None else shoff + shnum * shentsize
    return bytes(head) + b"\0" * (total - 64)


def test_symlinks_relative_absolute_and_chained():
    fs = FakeFS(
        files={"/usr/bin/x86_64-linux-gnu-gcc-13": None, "/opt/ng/bin/ngspice": None},
        links={
            "/bin": "usr/bin",
            "/usr/bin/gcc": "gcc-13",
            "/usr/bin/gcc-13": "x86_64-linux-gnu-gcc-13",
            "/usr/bin/ngspice": "/opt/ng/bin/ngspice",
        },
    )
    assert fs.realpath("/bin/gcc") == "/usr/bin/x86_64-linux-gnu-gcc-13"
    assert fs.realpath("/bin/ngspice") == "/opt/ng/bin/ngspice"
    assert fs.realpath("/usr/bin/../bin/gcc") == "/usr/bin/x86_64-linux-gnu-gcc-13"
    assert fs.is_executable("/bin/gcc") and fs.is_file("/bin/ngspice")
    assert fs.exists("/usr/bin/gcc") and not fs.exists("/usr/bin/nope")


def test_link_loop_does_not_hang():
    fs = FakeFS(links={"/a": "/b", "/b": "/a"})
    assert fs.realpath("/a/x")  # returns something, unresolved
    assert not fs.is_file("/a")


def test_dirs_listing_and_content():
    fs = FakeFS(
        files={"/d/a.cm": "x", "/d/sub/b": b"\x00\x01"}, dirs=["/empty"], noexec=["/d/a.cm"]
    )
    assert fs.is_dir("/d") and fs.is_dir("/empty") and fs.is_dir("/") and not fs.is_dir("/d/a.cm")
    assert fs.listdir("/d") == ("a.cm", "sub") and fs.listdir("/empty") == ()
    assert fs.listdir("/nope") is None and "d" in fs.listdir("/")
    assert fs.read_text("/d/a.cm") == "x" and fs.read_text("/d/sub/b") == "\x00\x01"
    assert fs.read_bytes("/d/a.cm") == b"x" and fs.size("/d/sub/b") == 2
    assert not fs.is_executable("/d/a.cm") and fs.is_executable("/d/sub/b")
    unknown = FakeFS(files={"/f": None})
    assert unknown.read_text("/f") is None and unknown.read_bytes("/f") is None
    assert unknown.size("/f") is None and elf_intact(unknown, "/f") is None


def test_glob_names_is_case_insensitive():
    fs = FakeFS(files={"/h/eSim-2.6.AppImage": None, "/h/esim.appimage": None, "/h/x": None})
    assert glob_names(fs, "/h", "esim*.appimage") == ("/h/eSim-2.6.AppImage", "/h/esim.appimage")
    assert glob_names(fs, "/missing", "*") == ()


def test_elf_intact_detects_truncation():
    whole = elf64(shoff=4096)
    fs = FakeFS(files={"/ok.so": whole, "/half.so": whole[: len(whole) // 2], "/txt": "hello"})
    assert elf_intact(fs, "/ok.so") is True
    assert elf_intact(fs, "/half.so") is False  # eval fault F11: cut in half
    assert elf_intact(fs, "/txt") is False


def test_elf_intact_32_bit_and_big_endian():
    head = bytearray(52)
    head[0:4] = b"\x7fELF"
    head[4], head[5] = 1, 2  # 32-bit, big-endian
    head[32:36] = struct.pack(">I", 100)
    head[46:48] = struct.pack(">H", 40)
    head[48:50] = struct.pack(">H", 2)
    fs = FakeFS(files={"/a": bytes(head) + b"\0" * 128, "/b": bytes(head)})
    assert elf_intact(fs, "/a") is True and elf_intact(fs, "/b") is False
    short = FakeFS(files={"/c": b"\x7fELF\x02\x01" + b"\0" * 50})
    assert elf_intact(short, "/c") is False


def test_hostfs_on_real_files(tmp_path):
    lib = tmp_path / "lib.so"
    lib.write_bytes(elf64(shoff=256))
    tool = tmp_path / "tool"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    (tmp_path / "link").symlink_to(tool)
    fs = HostFS()
    assert fs.is_executable(str(tmp_path / "link")) and not fs.is_executable(str(lib))
    assert fs.realpath(str(tmp_path / "link")) == os.path.realpath(tool)
    assert fs.listdir(str(tmp_path)) == ("lib.so", "link", "tool")
    assert fs.read_text(str(tool)).startswith("#!") and fs.size(str(lib)) == 256 + 640
    assert elf_intact(fs, str(lib)) is True and fs.is_dir(str(tmp_path))
    assert fs.exists(str(tool)) and fs.is_file(str(tool))
    missing = str(tmp_path / "missing")
    assert fs.listdir(missing) is None and fs.read_text(missing) is None
    assert fs.read_bytes(missing) is None and fs.size(missing) is None
