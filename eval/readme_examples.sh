#!/usr/bin/env bash
# eval/readme_examples.sh: run every Ubuntu example of the README's command reference
# in fresh esimtm/full-24.04:d86c189 containers, exactly as written there, and save
# the output to docs/demo/commands/<scenario>.txt (the README quotes from these).
#
#   healthy  read-only commands on eSim as its own installer left it
#   F8       config: NGHDL_HOME lost (show, apply --dry-run, apply, rollback)
#   F13      plan and install: QtSvg missing from eSim's venv
#   F2       --quarantine-unowned, quarantine list and restore
#
# `esimtm` is a small wrapper on PATH that runs this checkout (python3 -m esimtm),
# so each line is the command a user types. install needs network (apt).
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname "$here")
out=$repo/docs/demo/commands
mkdir -p "$out"
DEBCACHE=${DEBCACHE:-$HOME/esimtm-debcache}

run() {  # run SCENARIO FAULT COMMANDS...
    local name=$1 fault=$2
    shift 2
    local script="set -u
sudo tee /usr/local/bin/esimtm > /dev/null <<'W'
#!/bin/sh
exec env PYTHONPATH=/esimtm/src PYTHONDONTWRITEBYTECODE=1 python3 -m esimtm \"\$@\"
W
sudo chmod 755 /usr/local/bin/esimtm
hash -r
"
    [ -n "$fault" ] && script+="bash /esimtm/eval/faults/$fault.sh > /tmp/fault.log 2>&1 || { echo FAULT_APPLY_FAILED; exit 3; }
"
    local c
    for c in "$@"; do
        script+="echo; echo '\$ $c'; $c; echo \"[exit \$?]\"
"
    done
    docker run --rm -v "$repo:/esimtm:ro" -v "$DEBCACHE:/oracle/debs:ro" -e COLUMNS=100 \
        "esimtm/full-24.04:d86c189" bash -c "$script" > "$out/$name.txt" 2>&1
    echo "$name: $(grep -c '^\[exit' "$out/$name.txt") commands, exits: $(grep -o '^\[exit [0-9]*\]' "$out/$name.txt" | tr -d '[]' | cut -d' ' -f2 | tr '\n' ' ')"
}

run healthy "" \
    "esimtm --version" \
    "esimtm status" \
    "esimtm status --deep" \
    "esimtm verify --profile analog" \
    "esimtm doctor" \
    "esimtm check-updates" \
    "esimtm update --dry-run" \
    "esimtm --json status | head -n 12" \
    "esimtm log --tail 3"

run F8 F8 \
    "esimtm config show" \
    "esimtm config apply --dry-run" \
    "esimtm config apply --yes" \
    "esimtm config rollback --list" \
    "esimtm config rollback --yes"

run F13 F13 \
    "esimtm plan --profile full" \
    "esimtm install --profile full --dry-run" \
    "esimtm install --profile full --yes" \
    "esimtm install --profile full --yes" \
    "esimtm status"

run F2 F2 \
    "esimtm plan --profile full" \
    "esimtm install --profile full --yes --quarantine-unowned" \
    "esimtm quarantine list" \
    "esimtm quarantine restore --yes" \
    "esimtm quarantine list"
