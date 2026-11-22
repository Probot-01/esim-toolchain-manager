#!/bin/bash
# inside Xvfb: open eeschema like eSim does, then the symbol chooser (key a)
eeschema one_resistor.kicad_sch > ee.log 2>&1 &
p=$!
titles() { echo "-- $1"; xwininfo -root -tree | grep -o '"[^"]*": ("eeschema' | sort -u; }
sleep 8
titles open
w=$(xdotool search --name "Schematic Editor" | head -1)
xdotool windowactivate --sync "$w" 2>&1
xdotool key --window "$w" a
sleep 10; titles "after a"; import -window root /shots/$FAULT.png
kill -0 $p && echo ALIVE
kill $p
