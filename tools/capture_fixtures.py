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
}


def capture(image: str) -> int:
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
    if variant:
        setup = run(["docker", "exec", cid, "bash", "-c", variant["setup"]], timeout=900)
        if setup.returncode != 0:
            print(f"!! setup failed for {image}: {setup.stderr.strip()[-300:]}", file=sys.stderr)
            run(["docker", "rm", "-f", cid])
            return 1
        commands = [(slug(a), a) for a in variant["commands"]] + variant["shell"]
    else:
        plain = COMMON + (FULL_EXTRA if image.startswith("full-") else [])
        commands = [(slug(argv), argv) for argv in plain] + SHELL
    try:
        for name, argv in commands:
            res = run(
                ["docker", "exec", "-e", "LC_ALL=C", cid, "bash", "-c", 'exec "$@"', "bash", *argv],
                timeout=120,
            )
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
    args = ap.parse_args(argv)
    unknown = [i for i in args.images if i not in IMAGES and i not in VARIANTS]
    if unknown:
        ap.error(f"unknown image(s): {', '.join(unknown)}")
    return max((capture(img) for img in args.images or IMAGES), default=0)


if __name__ == "__main__":
    raise SystemExit(main())
