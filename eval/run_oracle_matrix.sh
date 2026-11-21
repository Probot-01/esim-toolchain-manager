#!/usr/bin/env bash
# eval/run_oracle_matrix.sh: run the oracle on every fault case, N times.
#
# Every case runs in a FRESH container of esimtm/full-24.04:d86c189
# (docker run --rm, never reused):
#   1. faults/<case>.sh  (apply, as user esim)
#   2. oracle.sh         -> eval/runs/run<N>/<case>.json
# and, once per case (in run 1), a separate fresh container for eSim's own doctor:
#   faults/<case>.sh, then `esim --doctor` -> eval/doctor/<case>.txt
#
# Then eval/summarize_matrix.py writes eval/oracle_truth.json and .md.
#
# Usage: eval/run_oracle_matrix.sh [runs=3] [case ...]
# Needs: ~/refs/eSim at the pinned SHA, and the deb cache in $DEBCACHE
# (default ~/esimtm-debcache; see eval/README.md).
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
IMAGE=esimtm/full-24.04:d86c189
REFS=${ESIM_REFS:-$HOME/refs/eSim}
DEBCACHE=${DEBCACHE:-$HOME/esimtm-debcache}
RUNS=${1:-3}
shift || true
CASES=("$@")
[ ${#CASES[@]} -gt 0 ] || CASES=(H0 H1 F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 F13 F14 F15)

mounts=(-v "$REFS:/oracle/eSim:ro" -v "$here:/oracle/eval:ro" -v "$DEBCACHE:/oracle/debs:ro")
mkdir -p "$here/doctor"
t0=$SECONDS
for run in $(seq 1 "$RUNS"); do
    out="$here/runs/run$run"
    mkdir -p "$out"
    for c in "${CASES[@]}"; do
        s=$SECONDS
        docker run --rm "${mounts[@]}" "$IMAGE" bash -c "
            if ! bash /oracle/eval/faults/$c.sh > /tmp/apply.log 2>&1; then
                echo '{\"apply_failed\": true, \"log\": '\"\$(tail -c 400 /tmp/apply.log | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))')\"'}'
                exit 3
            fi
            bash /oracle/eval/oracle.sh 2>/tmp/oracle.err" > "$out/$c.json"
        rc=$?
        printf 'run %s %-4s rc=%s %3ss  %s\n' "$run" "$c" "$rc" "$((SECONDS - s))" \
            "$(python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(' '.join(f'{k}={v}' for k,v in d.items() if isinstance(v,str)) or d)" "$out/$c.json" 2>/dev/null)"
        if [ "$run" = 1 ]; then
            docker run --rm "${mounts[@]}" "$IMAGE" bash -c "
                bash /oracle/eval/faults/$c.sh > /dev/null 2>&1 || echo '(fault apply failed)'
                esim --doctor; echo \"doctor_rc=\$?\"" > "$here/doctor/$c.txt" 2>&1
        fi
    done
done
echo "matrix: ${#CASES[@]} cases x $RUNS runs in $((SECONDS - t0)) s"
python3 "$here/summarize_matrix.py" "$here"
