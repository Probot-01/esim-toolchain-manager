#!/usr/bin/env bash
# id: F14
# desc: KiCad sym-lib-table row still points at ${KICAD6_SYMBOL_DIR} (an old, unrewritten template row).
# source: install-eSim.sh:989-992 (the installer rewrites ${KICAD6_SYMBOL_DIR}/eSim_* to absolute
#         paths; this undoes it for one library)
# emulated: no
set -eu
t=$(ls -d "$HOME"/.config/kicad/*/sym-lib-table | sort -V | tail -1)
sed -i -E '0,/\(uri "[^"]*\/eSim_Analog\.kicad_sym"\)/s//(uri "${KICAD6_SYMBOL_DIR}\/eSim_Analog.kicad_sym")/' "$t"
grep -q 'KICAD6_SYMBOL_DIR}/eSim_Analog' "$t"
