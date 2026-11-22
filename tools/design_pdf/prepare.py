"""Prepare docs/design.md for the PDF (run by tools/build_design_pdf.sh).

  - drops the Markdown title (the PDF has a title page instead);
  - writes the mermaid architecture diagram to arch.mmd and puts the rendered
    image (arch.pdf, made by mermaid-cli) in its place;
  - turns repository-relative links into links to the file on GitHub.

    python3 prepare.py docs/design.md OUT_DIR
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = "https://github.com/Probot-01/esim-toolchain-manager/blob/final/"


def main(src: str, out: str) -> int:
    text = Path(src).read_text(encoding="utf-8")
    outdir = Path(out)
    text = re.sub(r"\A# [^\n]*\n+", "", text, count=1)
    # the PDF has its own table of contents, with page numbers
    text = re.sub(r"\nContents\n\n(?:\d+\. [^\n]*\n)+", "\n", text, count=1)

    text = re.sub(r"\]\((?!https?:|#)([^)]+)\)", lambda m: f"]({REPO}{m.group(1)})", text)
    # the body font has no Greek letters: set the RC formula as mathematics instead
    text = text.replace("5(1-e^-t/τ)", "$5(1-e^{-t/\\tau})$")

    def diagram(m: re.Match) -> str:
        # left to right: top-down puts the CLI's ten modules side by side, far too
        # wide for an A4 page; left to right stacks them and keeps the text readable
        body = m.group(1).replace("flowchart TD", "flowchart LR", 1)
        (outdir / "arch.mmd").write_text(body, encoding="utf-8")
        return "![The modules of esimtm and how they call each other.](arch.pdf){width=100%}\n"

    text, n = re.subn(r"```mermaid\n(.*?)```\n", diagram, text, flags=re.S)
    if n != 1:
        print(f"expected one mermaid diagram, found {n}", file=sys.stderr)
        return 1
    (outdir / "design.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
