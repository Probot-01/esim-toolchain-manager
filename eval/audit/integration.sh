#!/usr/bin/env bash
# eval/audit/integration.sh: every esimtm command in ONE container, in the order a
# user would run them, on fault F8 (NGHDL_HOME missing), with eSim's real flows
# (eval/oracle.sh) as the judge before and after. Output: eval/audit/integration.log
#
#   bash eval/audit/integration.sh          # needs the esimtm/full-24.04 image and network
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
REFS=${ESIM_REFS:-$HOME/refs/eSim}
DEBCACHE=${DEBCACHE:-$HOME/esimtm-debcache}
LOG="$HERE/integration.log"

read -r -d '' SESSION <<'EOF'
set +e
E="env PYTHONPATH=/esimtm/src python3 -m esimtm"
step() { echo; echo "===== \$ esimtm $*" | tr -d '\\'; $E "$@"; echo "===== exit $?"; }
oracle() { echo; echo "===== oracle ($1)"; bash /oracle/eval/oracle.sh 2>/dev/null \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print({k: d[k] for k in d if k not in ("reasons","values")})'; }
bash /esimtm/eval/faults/F8.sh > /dev/null 2>&1 || echo FAULT_FAILED
# the oracle is single-shot per container: a second NgVeri build of d_flop blocks on
# eSim's modal "symbol already exists" warning (createkicad.py:78). So the "before"
# run skips ngveri, and the run at the end has all six flows.
ORACLE_FLOWS="simulation dcosim kicad gui nghdl" oracle "after fault F8, ngveri skipped"
step status
step doctor
step plan --profile full
step install --profile full --yes
step status --deep
step verify
step config show
sed -i '/^NGHDL_HOME/d' ~/.nghdl/config.ini   # break it again, to exercise apply/rollback
cp ~/.nghdl/config.ini /tmp/broken.ini
step config apply --dry-run
step config apply --yes
echo "after apply: $(grep -c '^NGHDL_HOME' ~/.nghdl/config.ini) NGHDL_HOME line(s)"
step config rollback --yes
cmp -s /tmp/broken.ini ~/.nghdl/config.ini && echo "rollback: byte-identical to the file before apply" \
  || echo "rollback: DIFFERS from the file before apply"
step config apply --yes
step check-updates --refresh
step update --dry-run
echo; echo "===== \$ esimtm --json status --deep | json_check.py status" | tr -d '\\'
$E --json status --deep > /tmp/s.json; echo "===== exit $?"
python3 /esimtm/eval/audit/json_check.py status < /tmp/s.json
step log --tail 8
oracle "after esimtm"
EOF

docker run --rm -u esim -e COLUMNS=100 -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$REPO:/esimtm:ro" -v "$REFS:/oracle/eSim:ro" -v "$REPO/eval:/oracle/eval:ro" \
  -v "$DEBCACHE:/oracle/debs:ro" esimtm/full-24.04:d86c189 bash -c "$SESSION" 2>&1 | tee "$LOG"
