#!/bin/sh
# esimtm verify kicad-gui: run inside xvfb-run. Opens a schematic in eeschema the
# way eSim does (`eeschema <file>`, src/projManagement/Kicad.py:92), waits for its
# window, prints every eeschema window title, then closes it.
#   usage: kicad_gui.sh EESCHEMA SCHEMATIC SECONDS
# exit 0: the editor window showed the schematic and eeschema was still running
#      3: no editor window with the schematic within SECONDS
#      4: eeschema exited by itself (its exit status and log follow)
ee=$1 sch=$2 limit=$3
stem=$(basename "$sch" .kicad_sch)
"$ee" "$sch" > eeschema.log 2>&1 &
pid=$!
titles() {
    xwininfo -root -tree 2>/dev/null | sed -n 's/^ *0x[0-9a-f]* "\(.*\)": ("eeschema".*/\1/p' | sort -u
}
i=0 found=0
while [ "$i" -lt "$limit" ]; do
    sleep 1
    i=$((i + 1))
    if ! kill -0 "$pid" 2>/dev/null; then
        wait "$pid"
        echo "EXITED $?"
        tail -n 6 eeschema.log
        exit 4
    fi
    if titles | grep -q "^$stem .*Schematic Editor"; then
        found=1
        sleep 2  # let a dialog that opens with the file appear
        break
    fi
done
titles | sed 's/^/WINDOW /'
if ! kill -0 "$pid" 2>/dev/null; then
    echo "EXITED"
    tail -n 6 eeschema.log
    exit 4
fi
kill "$pid" 2>/dev/null
wait "$pid" 2>/dev/null
echo "SECONDS $i"
[ "$found" = 1 ] && exit 0
exit 3
