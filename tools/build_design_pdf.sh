#!/usr/bin/env bash
# tools/build_design_pdf.sh: docs/design.md -> docs/design.pdf, formal and black and white.
#
# Everything runs in Docker (nothing is installed on the host):
#   1. tools/design_pdf/prepare.py: drop the Markdown title, cut out the mermaid
#      diagram, make repository links absolute GitHub links;
#   2. minlag/mermaid-cli: the diagram as a vector PDF, neutral (grey) theme;
#   3. pandoc/extra (xelatex, Latin Modern): title page, contents, A4, 2.5 cm
#      margins, 11 pt serif, page numbers, no colour (no syntax highlighting,
#      black links), tables sized to their content (tools/design_pdf/formal.lua).
# Usage: tools/build_design_pdf.sh [DATE]     (default: today, e.g. "23 November 2026")
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
date_text=${1:-$(date '+%-d %B %Y')}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
chmod 777 "$work"
cp tools/design_pdf/* "$work/"
sed "s/\\\\DOCDATE/$date_text/" tools/design_pdf/titlepage.tex > "$work/titlepage.tex"
python3 tools/design_pdf/prepare.py docs/design.md "$work"
# the diagram as a vector PDF, printed by mermaid-cli's own browser (which has the fonts);
# the neutral theme is grey on white
echo '{"theme": "neutral"}' > "$work/mermaid.json"
docker run --rm -u "$(id -u):$(id -g)" -v "$work:/data" minlag/mermaid-cli:11.4.2 \
    -i /data/arch.mmd -o /data/arch.pdf -c /data/mermaid.json -b white --pdfFit > /dev/null
docker run --rm -v "$work:/data" -w /data pandoc/extra:3.5 \
    design.md -o design.pdf --pdf-engine=xelatex --no-highlight --toc-depth=2 \
    --lua-filter=formal.lua -H header.tex -B titlepage.tex \
    -V documentclass=article -V papersize=a4 -V geometry:margin=2.5cm -V fontsize=11pt \
    -V linestretch=1.1 -V secnumdepth=0
cp "$work/design.pdf" docs/design.pdf
echo "wrote docs/design.pdf"
