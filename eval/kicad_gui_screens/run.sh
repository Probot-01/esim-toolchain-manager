#!/bin/bash
# eval/kicad_gui_screens/run.sh: the exploration behind the kicad-gui check (D23).
# For each case (default H0 F14; CASES=F7 for KiCad 10): resolve the sym-lib-table
# rows (resolve_table.py), open one_resistor in eeschema under Xvfb with a copy of
# the KiCad settings, press a (place symbol: loads every library) and save a
# screenshot to $SHOTS/<case>.png. The screenshots are in docs/demo/kicad-gui-*.png.
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
for f in ${CASES:-H0 F14}; do
echo "######## $f"
docker run --rm -v "$PWD:/esimtm:ro" -v "$S:/s:ro" -v "${SHOTS:-/tmp}:/shots" -v "$HOME/refs/eSim:/oracle/eSim:ro" \
    -v "$HOME/esimtm-debcache:/oracle/debs:ro" -e FAULT=$f esimtm/full-24.04:d86c189 bash -c '
sudo apt-get update -qq >/dev/null 2>&1; sudo apt-get install -y -qq --no-install-recommends xvfb xauth x11-utils xdotool imagemagick >/dev/null 2>&1
[ "$FAULT" != H0 ] && bash /esimtm/eval/faults/$FAULT.sh >/dev/null 2>&1; python3 /s/resolve_table.py
d=$(mktemp -d); cp /esimtm/src/esimtm/verify/data/one_resistor.kicad_sch $d/
mkdir -p $d/cfg; cp -r ~/.config/kicad/* $d/cfg/
ls $d/cfg
for v in $d/cfg/*/; do echo "{}" > $v/kicad_common.json; done
cd $d
KICAD_CONFIG_HOME=$d/cfg xvfb-run -a -s "-screen 0 1280x1024x24" bash /s/inside_xvfb.sh
echo "--- ee.log"; tail -20 ee.log
'
done
