#!/usr/bin/env bash
# eval/run_eval.sh: rerun the development-set evaluation (detection x3, repairs, runtime, scoring).
# Arguments go to eval/eval_matrix.py, e.g. --runs 3, --skip-repairs, --score-only.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec python3 eval/eval_matrix.py "$@"
