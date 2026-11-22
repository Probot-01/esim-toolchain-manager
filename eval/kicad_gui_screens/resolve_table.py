"""Resolve every row of the user's KiCad symbol library table, as KiCad 9 does.

Run inside an esimtm reference container by eval/kicad_gui_screens/run.sh, before
eeschema is opened. ${KICADn_SYMBOL_DIR} is taken as /usr/share/kicad/symbols, the
directory KiCad 9 itself named for F14 (eval/results/kicad-gui.md). Prints the row
counts, the rows whose file does not exist, and eSim's own rows (eSim_* or under
~/.esim), so the screenshot of KiCad's load errors can be compared with them.
"""

from __future__ import annotations

import glob
import os
import re

SYMBOLS = "/usr/share/kicad/symbols"
ROW = re.compile(r'\(lib \(name "([^"]*)"\)\(type "([^"]*)"\)\(uri "([^"]*)"\)')
VAR = re.compile(r"\$\{(\w+)\}")


def resolve(uri: str) -> str:
    def sub(m: re.Match) -> str:
        name = m.group(1)
        if name in os.environ:
            return os.environ[name]
        return SYMBOLS if re.fullmatch(r"KICAD\d+_SYMBOL_DIR", name) else m.group(0)

    return VAR.sub(sub, uri)


def main() -> int:
    tables = sorted(glob.glob(os.path.expanduser("~/.config/kicad/*/sym-lib-table")))
    print("tables:", tables)
    if not tables:
        return 1
    with open(tables[-1]) as fh:
        rows = ROW.findall(fh.read())
    kinds: dict[str, int] = {}
    missing = []
    for name, kind, uri in rows:
        kinds[kind] = kinds.get(kind, 0) + 1
        path = resolve(uri)
        if not os.path.exists(path):
            missing.append((name, kind, path))
    print("rows", len(rows), kinds)
    print("missing", len(missing))
    for row in missing:
        print("  ", row)
    esim = [(n, u) for n, _, u in rows if n.startswith("eSim") or "esim" in u.lower()]
    print("esim rows:", esim)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
