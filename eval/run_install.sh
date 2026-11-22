#!/usr/bin/env bash
# eval/run_install.sh IMAGE PROFILE [FAULT]: one real install run, in a fresh container.
#
# In a new esimtm/IMAGE:d86c189 container (docker run --rm, never reused), as user esim:
#   1. apt-install python3 if the image has none (esimtm needs it; no probe looks at it)
#   2. apply eval/faults/FAULT.sh, if given (repair runs)
#   3. if the image has no eSim, copy the pinned eSim tree (as a user who downloaded
#      eSim would have it) to ~/eSim and pass --esim-home ~/eSim
#   4. esimtm install --profile PROFILE --yes        (timed)
#   5. esimtm status
#   6. esimtm install --profile PROFILE --yes again   (must plan zero actions)
#   7. esimtm --json log: each action must be logged exactly once
#   8. for repair runs, eval/oracle.sh (the ground truth) on the flows the fault breaks
#   8a. with INSTALL_FLAGS=--quarantine-unowned QUARANTINE_RESTORE=1: esimtm
#      quarantine restore --yes; the fault must be back. Not judged by a second
#      oracle run: in one container a second run fails nghdl and ngveri even on a
#      healthy machine (its first run builds and installs NGHDL and NgVeri models).
#      Instead: the fault script's own closing checks (its lines after `hash -r`),
#      and the tool states of `esimtm --json status --deep`
#   9. with ESIM_DOCTOR=1, eSim's own doctor (Application.py --doctor, in eSim's venv),
#      and the oracle's NgVeri pipeline pointed straight at the downloaded tree ~/eSim
#      (the oracle itself finds eSim only through the /usr/bin/esim launcher, which
#      eSim's own installer creates, not esimtm)
# and prints one JSON summary line, prefixed "RESULT ". Everything else is the
# full output, for the record.
#
# Needs Docker, the images, ~/refs/eSim at the pinned SHA and the deb cache
# (eval/README.md). Usage: eval/run_install.sh empty-24.04 analog
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname "$here")
IMAGE=$1
PROFILE=$2
FAULT=${3:-}
REFS=${ESIM_REFS:-$HOME/refs/eSim}
DEBCACHE=${DEBCACHE:-$HOME/esimtm-debcache}
ORACLE_FLOWS=${ORACLE_FLOWS:-}
INSTALL_FLAGS=${INSTALL_FLAGS:-}  # e.g. --quarantine-unowned (both installs)
QUARANTINE_RESTORE=${QUARANTINE_RESTORE:-}

docker run --rm \
    -v "$repo:/esimtm:ro" -v "$REFS:/oracle/eSim:ro" -v "$here:/oracle/eval:ro" \
    -v "$DEBCACHE:/oracle/debs:ro" \
    -e PYTHONPATH=/esimtm/src -e PYTHONDONTWRITEBYTECODE=1 -e COLUMNS=100 \
    -e FAULT="$FAULT" -e PROFILE="$PROFILE" -e ORACLE_FLOWS="$ORACLE_FLOWS" \
    -e ESIM_DOCTOR="${ESIM_DOCTOR:-}" -e INSTALL_FLAGS="$INSTALL_FLAGS" \
    -e QUARANTINE_RESTORE="$QUARANTINE_RESTORE" \
    "esimtm/$IMAGE:d86c189" bash -c '
set -u
command -v python3 >/dev/null || { sudo apt-get update -qq >/dev/null \
    && sudo apt-get install -y -qq --no-install-recommends python3 >/dev/null; }
if [ -n "$FAULT" ]; then
    bash /esimtm/eval/faults/$FAULT.sh > /tmp/fault.log 2>&1 || { echo "RESULT {\"fault_apply_failed\": true}"; exit 3; }
fi
tree_arg=()
if [ ! -f "$HOME/eSim/src/frontEnd/Application.py" ]; then
    mkdir -p "$HOME/eSim"
    tar -C /oracle/eSim --exclude=.git -cf - . | tar -C "$HOME/eSim" -xf -
    tree_arg=(--esim-home "$HOME/eSim")
fi
echo "=== install 1"
s=$SECONDS
python3 -m esimtm install --profile "$PROFILE" --yes $INSTALL_FLAGS "${tree_arg[@]}"; rc1=$?
t1=$((SECONDS - s))
echo "=== status"
python3 -m esimtm status; rc_status=$?
echo "=== install 2"
s=$SECONDS
python3 -m esimtm install --profile "$PROFILE" --yes $INSTALL_FLAGS "${tree_arg[@]}" > /tmp/second.txt; rc2=$?
t2=$((SECONDS - s))
cat /tmp/second.txt
grep -q "Nothing to install." /tmp/second.txt && second_noop=true || second_noop=false
python3 -m esimtm --json log --tail 1000 > /tmp/log.json
oracle="{}"
if [ -n "$FAULT" ] || [ -n "$ORACLE_FLOWS" ]; then
    echo "=== oracle"
    oracle=$(bash /oracle/eval/oracle.sh 2>/tmp/oracle.err) || true
    echo "$oracle"
fi
restore_rc=null
oracle_restored="{}"
if [ -n "$QUARANTINE_RESTORE" ]; then
    echo "=== quarantine list"
    python3 -m esimtm quarantine list
    echo "=== quarantine restore"
    python3 -m esimtm quarantine restore --yes; restore_rc=$?
    ls -l /usr/local/bin
    echo "=== the closing checks of the fault script (the fault must be back)"
    sed -n "/^hash -r/,\$p" "/esimtm/eval/faults/$FAULT.sh"
    sed -n "/^hash -r/,\$p" "/esimtm/eval/faults/$FAULT.sh" | bash -eu; fault_back=$?
    python3 -m esimtm --json status --deep > /tmp/restored.json
    oracle_restored=$(python3 -c "import json; d = json.load(open(\"/tmp/restored.json\")); print(json.dumps({\"fault_checks_rc\": $fault_back, \"states\": {t[\"tool\"]: t[\"state\"] for t in d[\"tools\"]}}))")
    echo "$oracle_restored"
fi
doctor_rc=null
ngveri_tree_rc=null
if [ -n "${ESIM_DOCTOR:-}" ]; then
    # a downloaded tree has no ~/.esim/config.ini (the eSim installer writes it);
    # esimtm install writes it as install-eSim.sh does: no separate step
    echo "=== ~/.esim/config.ini after install"
    grep -E "^eSim_HOME" "$HOME/.esim/config.ini" || echo "MISSING ~/.esim/config.ini eSim_HOME"
    echo "=== eSim doctor"
    (cd "$HOME/eSim/src/frontEnd" && "$HOME/.esim/env/bin/python3" Application.py --doctor); doctor_rc=$?
    echo "=== NgVeri pipeline on ~/eSim (eval/oracle_ngveri.py, direct)"
    (cd /tmp && timeout 900 "$HOME/.esim/env/bin/python3" /oracle/eval/oracle_ngveri.py "$HOME/eSim" \
        /oracle/eSim/library/SubcircuitLibrary/AN1186/d_flop.v > /tmp/ngveri.txt 2>&1); ngveri_tree_rc=$?
    grep -E "^STEP" /tmp/ngveri.txt
    [ "$ngveri_tree_rc" = 0 ] || { echo "--- its last lines:"; tail -n 15 /tmp/ngveri.txt; }
fi
python3 - "$rc1" "$t1" "$rc_status" "$rc2" "$t2" "$second_noop" "$oracle" "$doctor_rc" "$ngveri_tree_rc" "$restore_rc" "$oracle_restored" <<PY
import json, sys, collections
rc1, t1, rcs, rc2, t2, noop, oracle, doctor_rc, ngveri_tree_rc, restore_rc, oracle2 = sys.argv[1:]
log = json.load(open("/tmp/log.json"))["entries"]
starts = [tuple(r["tools"]) for r in log if r.get("event") == "action" and r.get("phase") == "start"]
ends = [r for r in log if r.get("event") == "action" and r.get("phase") == "end"]
counts = collections.Counter(starts)
installs = [r for r in log if r.get("command") == "install"]
try:
    oracle = json.loads(oracle)
except ValueError:
    oracle = {"unparsed": oracle[-300:]}
try:
    oracle2 = json.loads(oracle2)
except ValueError:
    oracle2 = {"unparsed": oracle2[-300:]}
print("RESULT " + json.dumps({
    "install_rc": int(rc1), "install_seconds": int(t1), "status_rc": int(rcs),
    "second_rc": int(rc2), "second_seconds": int(t2), "second_noop": noop == "true",
    "actions": [{"tools": list(t), "times_logged": n} for t, n in counts.items()],
    "each_action_once": all(n == 1 for n in counts.values()),
    "action_seconds": {",".join(r["tools"]): r.get("seconds") for r in ends},
    "after": installs[0]["tools"] if installs else None,
    "oracle": {k: v for k, v in oracle.items() if k != "values"},
    "doctor_rc": json.loads(doctor_rc),
    "ngveri_on_tree_rc": json.loads(ngveri_tree_rc),
    "install_flags": "$INSTALL_FLAGS",
    "restore_rc": json.loads(restore_rc),
    "after_restore": oracle2,
}))
PY
'
