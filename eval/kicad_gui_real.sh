#!/usr/bin/env bash
# eval/kicad_gui_real.sh [CASE ...]: the optional kicad-gui check on real machines.
#
# For each case (default: H0 F7 F14), in a fresh esimtm/full-24.04:d86c189 container:
# apply eval/faults/<case>.sh (not for H0), run `esimtm verify --gui` once WITHOUT
# Xvfb (the check must be skipped), then apt-install xvfb and x11-utils and run
# `esimtm --json status --deep --gui`, and print the kicad-gui result as one line
#   GUI <case> {"skipped": "...", "ok": ..., "message": "...", "kicad_state": "..."}
# Also checks that ~/.config/kicad is byte-identical before and after the --gui run
# (measured after `verify` already ran the default kicad check once).
# Needs network for the two apt packages. Results: eval/results/kicad-gui.md
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname "$here")
DEBCACHE=${DEBCACHE:-$HOME/esimtm-debcache}
for case in "${@:-H0 F7 F14}"; do
  for c in $case; do
    docker run --rm -v "$repo:/esimtm:ro" -v "$DEBCACHE:/oracle/debs:ro" \
        -e PYTHONPATH=/esimtm/src -e PYTHONDONTWRITEBYTECODE=1 -e CASE="$c" \
        esimtm/full-24.04:d86c189 bash -c '
set -u
if [ "$CASE" != H0 ]; then bash /esimtm/eval/faults/$CASE.sh > /tmp/fault.log 2>&1 || { echo "GUI $CASE {\"fault_apply_failed\": true}"; exit 3; }; fi
python3 -m esimtm --json verify --gui > /tmp/nox.json
sudo apt-get update -qq > /dev/null 2>&1
sudo apt-get install -y -qq --no-install-recommends xvfb xauth x11-utils > /dev/null 2>&1
before=$(cd ~/.config/kicad && find . -type f -exec sha256sum {} + | sort)
python3 -m esimtm --json status --deep --gui > /tmp/deep.json
after=$(cd ~/.config/kicad && find . -type f -exec sha256sum {} + | sort)
[ "$before" = "$after" ] || { echo "--- ~/.config/kicad changed:"; diff <(echo "$before") <(echo "$after"); }
python3 - "$( [ "$before" = "$after" ] && echo yes || echo no )" <<PY
import json, sys
nox = {c["check"]: c for c in json.load(open("/tmp/nox.json"))["checks"]}["kicad-gui"]
deep = json.load(open("/tmp/deep.json"))
gui = {c["check"]: c for c in deep["checks"]}["kicad-gui"]
kicad = {t["tool"]: t for t in deep["tools"]}["kicad"]
print("GUI $CASE " + json.dumps({
    "without_xvfb": {"ran": nox["ran"], "message": nox["message"]},
    "ran": gui["ran"], "ok": gui["ok"], "message": gui["message"], "seconds": gui["seconds"],
    "tail": gui["tail"], "kicad_state": kicad["state"], "kicad_reason": kicad["reason"],
    "user_kicad_settings_unchanged": sys.argv[1] == "yes"}))
PY
'
  done
done
