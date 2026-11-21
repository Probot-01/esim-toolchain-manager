"""Turn a fixture directory into a machine the probes can look at.

``world("full-24.04")`` returns a FakeFS and a FakeRunner rebuilt from what
was captured in that image (``fixtures/<image>/*.json``). Nothing is made up
about the tools: every file, link and command answer comes from a capture.

How the filesystem is rebuilt, from the captured commands:
  cat F           (rc 0)  F exists with that content
  ls -1 D         (rc 0)  each listed name exists in D (content unknown)
  readlink -f P   (rc 0)  the real path exists; P links to it when they differ
  which -a N      (rc 0)  each listed path exists and is executable
  /abs/tool ...           a command run by absolute path exists, unless the
                          capture says bash could not find it
plus the usrmerge links every Ubuntu image has (/bin -> usr/bin, ...).
Files whose content was not captured read as None, so a content check such
as the ELF test answers "unknown", never "broken".

Variants layer on top: ``world("full-24.04", "full-24.04+F3")``.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from esimtm.hostfs import FakeFS
from esimtm.runner import FakeRunner, Result, load_fixture_dir

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
HOME = "/home/esim"
# the PATH of the reference images (Ubuntu docker default)
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ENV = {"HOME": HOME, "PATH": PATH}
USRMERGE = {"/bin": "usr/bin", "/sbin": "usr/sbin", "/lib": "usr/lib", "/lib64": "usr/lib64"}
_BASH_NOT_FOUND = re.compile(r"exec: .*: not found")


def results(*dirs: str) -> dict[tuple[str, ...], Result]:
    merged: dict[tuple[str, ...], Result] = {}
    for d in dirs:
        merged.update(load_fixture_dir(FIXTURES / d))
    return merged


def build_fs(captured: dict[tuple[str, ...], Result]) -> FakeFS:
    fs = FakeFS(links=USRMERGE)
    for argv, res in captured.items():
        if res.rc != 0:
            continue
        if argv[0] == "cat" and len(argv) == 2:
            fs.add(argv[1], res.stdout)
        elif argv[:2] == ("ls", "-1") and len(argv) == 3:
            for name in res.stdout.split():
                path = posixpath.join(argv[2], name)
                if path not in fs.files:
                    fs.add(path)
    for argv, res in captured.items():
        if argv[:2] == ("readlink", "-f") and res.rc == 0:
            path, real = argv[2], res.stdout.strip()
            if real not in fs.files:
                fs.add(real)
            if fs.realpath(path) != real:
                fs.link(path, real)
    for argv, res in captured.items():
        if argv[:2] == ("which", "-a") and res.rc == 0:
            for path in res.stdout.split():
                if not fs.is_file(path):
                    fs.add(path)
        tool = argv[2] if argv[0] == "env" and len(argv) > 2 else argv[0]
        if tool.startswith("/") and not _BASH_NOT_FOUND.search(res.stderr):
            if not fs.is_file(tool):
                fs.add(tool)
    return fs


def world(*dirs: str) -> tuple[FakeFS, FakeRunner]:
    captured = results(*dirs)
    return build_fs(captured), FakeRunner(captured)


def release(image: str) -> str:
    text = results(image)[("cat", "/etc/os-release")].stdout
    return re.search(r'^VERSION_ID="?([^"\n]+)', text, re.M).group(1)
