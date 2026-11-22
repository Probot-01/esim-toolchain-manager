#!/usr/bin/env bash
# tools/ci_clean.sh: the ubuntu job of .github/workflows/ci.yml, in clean containers.
#
# Copies the files git would commit (tracked plus new, not ignored) into a fresh
# python:<version> container, as a non-root user, and runs the job's steps:
#   python -m pip install -e ".[dev]"; python -m pytest -q; python -m ruff check src tests tools eval
# Usage: tools/ci_clean.sh [PYTHON_VERSION ...]   (default: 3.11 3.12). Needs Docker.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.."
src=$(mktemp -d)
trap 'rm -rf "$src"' EXIT
git ls-files -z --cached --others --exclude-standard | tar --null -T - -cf - | tar -x -C "$src"
fail=0
for py in "${@:-3.11 3.12}"; do
  for v in $py; do
    echo "== python $v"
    docker run --rm -v "$src:/src:ro" "python:$v" bash -c '
useradd -m runner > /dev/null 2>&1
su runner -s /bin/bash -c "cp -r /src ~/w && cd ~/w \
  && python -m pip install -q -e \".[dev]\" > /dev/null 2>&1 \
  && { python -m pytest -q > ~/pytest.log 2>&1; rc=\$?; grep -E \"passed|failed|error\" ~/pytest.log \
       | tail -n 1; echo \"pytest exit \$rc\"; [ \$rc = 0 ] || { tail -n 40 ~/pytest.log; false; }; } \
  && python -m ruff check src tests tools eval"' || fail=1
  done
done
[ "$fail" = 0 ] && echo "ci-clean: every job passed" || { echo "ci-clean: FAILED"; exit 1; }
