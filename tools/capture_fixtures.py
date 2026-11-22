#!/usr/bin/env python3
"""Capture the esimtm fixture corpus from the reference Docker images.

For each image, start one throwaway container, run a fixed list of probe
commands inside it with LC_ALL=C, and save one JSON file per command:

    fixtures/<IMAGE>/<CMD-SLUG>.json   ->   {"argv", "rc", "stdout", "stderr"}

Every command goes through ``bash -c 'exec "$@"'`` so a missing binary still
gives a normal result (rc 127 and bash's "not found" message on stderr) rather
than a Docker error. ``argv`` records the command itself, without that wrapper.

Usage (from the repo root, on a host with Docker):
    python3 tools/capture_fixtures.py                  # all images
    python3 tools/capture_fixtures.py full-24.04       # just one
    python3 tools/capture_fixtures.py --extras IMAGE   # add the Phase 3 probe commands
    python3 tools/capture_fixtures.py --plan-sizes IMAGE  # apt download sizes for plans
    python3 tools/capture_fixtures.py --policies IMAGE    # apt-cache policy for check-updates

Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ESIM_TAG = "d86c189"
IMAGES = ["empty-24.04", "empty-26.04", "analog-24.04", "full-24.04"]
REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "fixtures"

PACKAGES = [
    "kicad",
    "ngspice",
    "verilator",
    "ghdl",
    "ghdl-llvm",
    "ghdl-mcode",
    "iverilog",
    "make",
    "gcc",
    "python3-pyqt6",
]
WHICH = ["ngspice", "kicad", "kicad-cli", "verilator", "ghdl", "iverilog", "vvp", "make", "gcc"]

COMMON: list[list[str]] = [
    ["ngspice", "--version"],
    ["ngspice", "-v"],
    ["kicad-cli", "version"],
    ["verilator", "--version"],
    ["ghdl", "--version"],
    ["iverilog", "-V"],
    ["vvp", "-V"],
    ["make", "--version"],
    ["gcc", "--version"],
    ["python3", "--version"],
    ["cat", "/etc/os-release"],
    *[["dpkg-query", "-W", p] for p in PACKAGES],
    *[["apt-cache", "policy", p] for p in PACKAGES],
    *[["which", "-a", b] for b in WHICH],
]

# eSim-installed paths in full-24.04. HOME is /home/esim; NGHDL_HOME comes from
# ~/.nghdl/config.ini (nghdl/install-nghdl.sh createConfigFile), and the eSim
# venv is ~/.esim/env (Ubuntu/install-eSim.sh installDependency).
HOME = "/home/esim"
NGHDL_HOME = f"{HOME}/nghdl-simulator"
FULL_EXTRA: list[list[str]] = [
    ["cat", f"{HOME}/.nghdl/config.ini"],
    ["cat", f"{HOME}/.esim/config.ini"],
    [f"{NGHDL_HOME}/install_dir/bin/ngspice", "--version"],
    ["ls", "-1", f"{NGHDL_HOME}/install_dir/lib/ngspice"],
    [f"{NGHDL_HOME}/iverilog/bin/iverilog", "-V"],
    [f"{NGHDL_HOME}/iverilog/bin/vvp", "-V"],  # fails: libvvp.so.1 not on loader path
    ["env", f"LD_LIBRARY_PATH={NGHDL_HOME}/iverilog/lib", f"{NGHDL_HOME}/iverilog/bin/vvp", "-V"],
    ["ls", "-1", f"{NGHDL_HOME}/iverilog/lib"],
    ["readlink", "-f", "/usr/bin/ngspice"],
    [f"{HOME}/.esim/env/bin/python3", "--version"],
    [f"{HOME}/.esim/env/bin/python3", "-m", "pip", "list", "--format=json"],
]

# Commands that need a shell, saved under an explicit slug. The GHDL smoke test
# is the one from nghdl/install-nghdl.sh ghdl_smoke(): `ghdl --version` can
# succeed while the backend cannot compile (ghdl-llvm on 24.04).
GHDL_SMOKE = (
    'cd "$(mktemp -d)" && '
    "printf 'entity t is end t;\\narchitecture a of t is begin end a;\\n' > t.vhdl && "
    "ghdl -a t.vhdl && ghdl -e t"
)
SHELL: list[tuple[str, list[str]]] = [
    ("ghdl-compile-smoke", ["bash", "-c", GHDL_SMOKE]),
]


def slug(argv: list[str]) -> str:
    """Stable file name for a command: words joined by '_', unsafe chars dropped."""
    s = "_".join(argv)
    s = s.replace(HOME, "HOME")
    s = re.sub(r"[^A-Za-z0-9.+=-]+", "_", s).strip("_")
    return s[:120]


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", **kw)


# Variants: a reference image plus a setup step, with a short command list of
# their own. They answer specific manifest questions. Fixtures go to fixtures/<variant>/.
APT_NGSPICE = [
    ["ngspice", "--version"],
    ["dpkg-query", "-W", "ngspice"],
    ["readlink", "-f", "/usr/bin/ngspice"],
]
APT_NGSPICE_SHELL: list[tuple[str, list[str]]] = [
    (
        "dpkg-L-ngspice-code-models",
        ["bash", "-c", r"dpkg -L ngspice | grep -E '\.cm$|ivlng|\.vpi$'"],
    ),
    (
        "ls-apt-ngspice-code-model-dir",
        ["bash", "-c", "ls -1 /usr/lib/x86_64-linux-gnu/ngspice /usr/lib/ngspice 2>&1"],
    ),
]
GHDL_OLD = (
    "sudo apt-get install -y -qq --allow-downgrades"
    + "".join(
        f" {p}=4.1.0+dfsg-0ubuntu2"
        for p in ("ghdl-common", "libghdl-4-1-0", "ghdl-llvm", "ghdl-gcc")
    )
    + " > /dev/null"
)
VARIANTS: dict[str, dict] = {
    # Does apt's ngspice ship eSim's code models (ivlng, ghdl.cm)? Needs network for apt.
    "empty-24.04+apt-ngspice": {
        "image": "empty-24.04",
        "setup": "sudo apt-get install -y -qq ngspice > /dev/null",
        "commands": APT_NGSPICE,
        "shell": APT_NGSPICE_SHELL,
    },
    "empty-26.04+apt-ngspice": {
        "image": "empty-26.04",
        "setup": "sudo apt-get install -y -qq ngspice > /dev/null",
        "commands": APT_NGSPICE,
        "shell": APT_NGSPICE_SHELL,
    },
    # eval fault F3: ghdl-mcode installed, wrapper picks mcode. Needs the deb cache
    # (eval/README.md) mounted at /oracle/debs.
    "full-24.04+F3": {
        "image": "full-24.04",
        "setup": "bash /oracle/eval/faults/F3.sh",
        "commands": [["ghdl", "--version"], ["dpkg-query", "-W", "ghdl-mcode"]],
        "shell": SHELL,
        "mounts": ["-v", f"{REPO / 'eval'}:/oracle/eval:ro", "-v", "{debcache}:/oracle/debs:ro"],
    },
    # eval fault F13: PyQt6.QtSvg removed from the eSim venv. Only --extras is
    # captured for it (the venv import checks).
    "full-24.04+F13": {
        "image": "full-24.04",
        "setup": "bash /oracle/eval/faults/F13.sh",
        "commands": [],
        "shell": [],
        "mounts": ["-v", f"{REPO / 'eval'}:/oracle/eval:ro"],
    },
    # held-out fault HO5: hdlparse removed from the eSim venv (final audit, for the
    # venv pip-import check). Only --extras is captured for it.
    "full-24.04+HO5": {
        "image": "full-24.04",
        "setup": "bash /oracle/eval/faults/heldout/HO5.sh",
        "commands": [],
        "shell": [],
        "mounts": ["-v", f"{REPO / 'eval'}:/oracle/eval:ro"],
    },
    # check-updates (Phase 9): KiCad's 10.0 PPA added next to the 9.0 one, so apt's
    # candidate is past the tested maximum (eval F7's KiCad 10). Needs network.
    # Captured with --policies only.
    "full-24.04+kicad10-ppa": {
        "image": "full-24.04",
        "setup": "sudo add-apt-repository -y ppa:kicad/kicad-10.0-releases > /dev/null 2>&1",
        "commands": [],
        "shell": [],
    },
    # check-updates (Phase 9): GHDL taken back to noble's release version, so the
    # noble-updates build is a real update within the tested maximum. Needs network.
    "full-24.04+ghdl-old": {
        "image": "full-24.04",
        "setup": GHDL_OLD,
        "commands": [],
        "shell": [],
    },
}

# --------------------------------------------------------------------------
# Phase 3 extras (--extras): the exact commands esimtm's probes run, with the
# same absolute paths, so tests can replay a probe session without aliasing.
# Paths are discovered inside the container (which -a, readlink -f), so this
# list is built per container, not written out by hand.
APT_CODE_MODEL_DIR = "/usr/lib/x86_64-linux-gnu/ngspice"
VERSION_ARGS = {
    "ngspice": ["--version"],
    "kicad-cli": ["version"],
    "verilator": ["--version"],
    "ghdl": ["--version"],
    "iverilog": ["-V"],
    "vvp": ["-V"],
    "make": ["--version"],
    "gcc": ["--version"],
}
VENV_PYTHON = f"{HOME}/.esim/env/bin/python3"
# the manifest import_checks, then its pip_import_checks
IMPORT_CHECKS = ["PyQt6.QtWidgets", "PyQt6.QtSvg", "PyQt6.Qsci", "hdlparse"]
SMOKE_DIR = "/tmp/esimtm-ghdl-smoke"
SMOKE_VHDL = "entity t is end t;\\narchitecture a of t is begin end a;\\n"


def extras(ex) -> list[tuple[str, list[str], str | None]]:
    """(slug, argv, workdir) for every Phase 3 probe command. ``ex`` runs argv in the container."""
    cmds: list[tuple[list[str], str | None]] = [
        (["cat", "/usr/bin/esim"], None),
        (["cat", f"{HOME}/eSim/VERSION"], None),
        (["cat", f"{HOME}/.esim/config.ini"], None),
        (["cat", f"{HOME}/.nghdl/config.ini"], None),
        (["flatpak", "info", "org.fossee.eSim"], None),
        (["dpkg-query", "-W", "-f=${Version}", "kicad"], None),
        (["ls", "-1", APT_CODE_MODEL_DIR], None),
        (["ls", "-1", f"{NGHDL_HOME}/install_dir/lib/ngspice"], None),
        (["ls", "-1", f"{NGHDL_HOME}/iverilog/lib"], None),
        (["ls", "-1", f"{HOME}/eSim/src/frontEnd"], None),
        # the directories ~/.nghdl/config.ini names, which esimtm.config checks exist
        (["ls", "-1", f"{NGHDL_HOME}/src/xspice/icm"], None),
        (["ls", "-1", f"{NGHDL_HOME}/release"], None),
        (["ls", "-1", f"{HOME}/eSim/nghdl"], None),
    ]
    paths: list[str] = []
    firsts: dict[str, str] = {}
    for b in WHICH:
        argv = ["which", "-a", b]
        cmds.append((argv, None))
        found = ex(argv).stdout.split()
        paths += [p for p in found if p not in paths]
        if found:
            firsts[b] = found[0]
    nghdl = {
        "ngspice": f"{NGHDL_HOME}/install_dir/bin/ngspice",
        "iverilog": f"{NGHDL_HOME}/iverilog/bin/iverilog",
        "vvp": f"{NGHDL_HOME}/iverilog/bin/vvp",
    }
    for name, path in nghdl.items():
        if ex(["test", "-x", path]).returncode == 0:
            paths.append(path)
            args = VERSION_ARGS[name]
            if name == "vvp":
                lib = f"LD_LIBRARY_PATH={NGHDL_HOME}/iverilog/lib"
                cmds.append((["env", lib, path, *args], None))
            else:
                cmds.append(([path, *args], None))
    reals: list[str] = []
    for path in paths:
        cmds.append((["readlink", "-f", path], None))
        real = ex(["readlink", "-f", path]).stdout.strip()
        if real and real not in reals:
            reals.append(real)
    cmds += [(["dpkg", "-S", real], None) for real in reals]
    for b, first in firsts.items():
        if b in VERSION_ARGS and b != "vvp":
            cmds.append(([first, *VERSION_ARGS[b]], None))
    if "vvp" in firsts:
        cmds.append((["env", "LD_LIBRARY_PATH=", firsts["vvp"], "-V"], None))
    if "ghdl" in firsts:
        ex(["bash", "-c", f"mkdir -p {SMOKE_DIR} && printf '{SMOKE_VHDL}' > {SMOKE_DIR}/t.vhdl"])
        cmds.append(([firsts["ghdl"], "-a", "t.vhdl"], SMOKE_DIR))
        cmds.append(([firsts["ghdl"], "-e", "t"], SMOKE_DIR))
    if ex(["test", "-x", VENV_PYTHON]).returncode == 0:
        cmds += [([VENV_PYTHON, "-c", f"import {m}"], None) for m in IMPORT_CHECKS]
    return [(slug(argv), argv, wd) for argv, wd in cmds]


def plan_sizes(image: str) -> list[tuple[str, list[str], None]]:
    """``apt-get install --print-uris`` for every package list the planner may size."""
    sys.path.insert(0, str(REPO / "src"))
    from esimtm.manifest import load_manifest
    from esimtm.planner import apt_package_sets

    release = image.split("+")[0].split("-")[-1]
    argvs = [
        ["apt-get", "install", "--print-uris", "-qq", "--no-install-recommends", *pkgs]
        for pkgs in apt_package_sets(load_manifest(), release)
    ]
    return [(slug(a), a, None) for a in argvs]


def policies(image: str) -> list[tuple[str, list[str], None]]:
    """``apt-cache policy`` for every package ``esimtm check-updates`` looks at."""
    sys.path.insert(0, str(REPO / "src"))
    from esimtm.manifest import load_manifest
    from esimtm.updates import policy_packages

    release = image.split("+")[0].split("-")[-1]
    argvs = [["apt-cache", "policy", p] for p in policy_packages(load_manifest(), release)]
    return [(slug(a), a, None) for a in argvs]


def capture(
    image: str, extras_only: bool = False, sizes_only: bool = False, policies_only: bool = False
) -> int:
    variant = VARIANTS.get(image)
    base = variant["image"] if variant else image
    ref = f"esimtm/{base}:{ESIM_TAG}"
    mounts = []
    if variant:
        debcache = str(Path.home() / "esimtm-debcache")
        mounts = [m.format(debcache=debcache) for m in variant.get("mounts", [])]
    started = run(
        ["docker", "run", "-d", "--rm", "-e", "LC_ALL=C", *mounts, ref, "sleep", "infinity"]
    )
    if started.returncode != 0:
        print(f"!! cannot start {ref}: {started.stderr.strip()}", file=sys.stderr)
        return 1
    cid = started.stdout.strip()
    out_dir = FIXTURES / image
    out_dir.mkdir(parents=True, exist_ok=True)

    def ex(argv: list[str], workdir: str | None = None) -> subprocess.CompletedProcess:
        where = ["-w", workdir] if workdir else []
        wrapped = ["bash", "-c", 'exec "$@"', "bash", *argv]
        return run(["docker", "exec", "-e", "LC_ALL=C", *where, cid, *wrapped], timeout=120)

    if variant:
        setup = run(["docker", "exec", cid, "bash", "-c", variant["setup"]], timeout=900)
        if setup.returncode != 0:
            print(f"!! setup failed for {image}: {setup.stderr.strip()[-300:]}", file=sys.stderr)
            run(["docker", "rm", "-f", cid])
            return 1
        commands = [(slug(a), a, None) for a in variant["commands"]]
        commands += [(n, a, None) for n, a in variant["shell"]]
    else:
        plain = COMMON + (FULL_EXTRA if image.startswith("full-") else [])
        commands = [(slug(argv), argv, None) for argv in plain] + [(n, a, None) for n, a in SHELL]
    try:
        if extras_only:
            commands = extras(ex)
        if sizes_only:
            commands = plan_sizes(image)
        if policies_only:
            commands = policies(image)
        for name, argv, workdir in commands:
            res = ex(argv, workdir)
            record = {
                "argv": argv,
                "rc": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
            }
            path = out_dir / f"{name}.json"
            path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
        print(f"{image}: {len(commands)} fixtures -> {out_dir.relative_to(REPO)}")
    finally:
        run(["docker", "rm", "-f", cid])
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "images",
        nargs="*",
        metavar="IMAGE",
        help=f"one of {', '.join(IMAGES + list(VARIANTS))} (default: the base images)",
    )
    ap.add_argument(
        "--extras",
        action="store_true",
        help="capture only the Phase 3 probe commands (exact absolute paths), adding files",
    )
    ap.add_argument(
        "--plan-sizes",
        action="store_true",
        help="capture only apt-get --print-uris for the planner's package lists",
    )
    ap.add_argument(
        "--policies",
        action="store_true",
        help="capture only apt-cache policy for the packages check-updates looks at",
    )
    args = ap.parse_args(argv)
    unknown = [i for i in args.images if i not in IMAGES and i not in VARIANTS]
    if unknown:
        ap.error(f"unknown image(s): {', '.join(unknown)}")
    runs = (
        capture(img, args.extras, args.plan_sizes, args.policies) for img in args.images or IMAGES
    )
    return max(runs, default=0)


if __name__ == "__main__":
    raise SystemExit(main())
