#!/usr/bin/env bash
# eval/fresh_clone.sh: follow the README's quick start as a new user would, in a fresh
# esimtm/empty-24.04 container, and print a transcript.
#
# The only departure from the README: the repository is copied in from a `git archive`
# of HEAD instead of `git clone` (the container has no GitHub credentials), and an
# eSim 2.6 tree (the pinned checkout, as a user who downloaded eSim has it) is put at
# ~/eSim so install can build eSim's ngspice; the README says to pass --esim-home then.
# Noisy steps (apt, pip, the simulator build) show only their last lines.
#
# Usage: eval/fresh_clone.sh > docs/demo/fresh-clone.txt
set -u
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname "$here")
archive=$(mktemp --suffix=.tar)
git -C "$repo" archive --format=tar --prefix=esim-toolchain-manager/ HEAD > "$archive"
docker run --rm -v "$archive:/in/repo.tar:ro" -v "${ESIM_REFS:-$HOME/refs/eSim}:/in/eSim:ro" \
    -e COLUMNS=100 esimtm/empty-24.04:d86c189 bash -c '
step() { echo; echo "\$ $*"; }
quiet() { echo; echo "\$ $*"; "$@" > /tmp/out.txt 2>&1; rc=$?; tail -n 4 /tmp/out.txt | sed "s/^/  | /"; echo "  [exit $rc]"; return $rc; }
shown() { echo; echo "\$ $*"; "$@"; echo "[exit $?]"; }
cd ~
echo "# fresh Ubuntu 24.04 container, user $(whoami), $(date -u +%Y-%m-%dT%H:%MZ)"
quiet sudo apt-get update
quiet sudo apt-get install -y git make python3 python3-venv
step "git clone https://github.com/Probot-01/esim-toolchain-manager.git   (here: copied from git archive of HEAD)"
tar -xf /in/repo.tar
step "(a downloaded eSim 2.6 tree at ~/eSim)"
mkdir -p ~/eSim && tar -C /in/eSim --exclude=.git -cf - . | tar -C ~/eSim -xf -
cd esim-toolchain-manager
quiet make venv
quiet make test
. .venv/bin/activate
shown esimtm status
shown esimtm plan --profile analog --esim-home ~/eSim
quiet esimtm install --profile analog --yes --esim-home ~/eSim
shown esimtm status --deep
shown esimtm log --tail 3
'
rc=$?
rm -f "$archive"
exit $rc
