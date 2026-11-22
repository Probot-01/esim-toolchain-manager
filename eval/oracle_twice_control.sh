#!/bin/bash
# control: the oracle run twice in one healthy full-24.04 container
cd /mnt/c/Users/91740/Desktop/github/MyProjects/Esim
here=$PWD/eval
docker run --rm -v "$here:/oracle/eval:ro" -v "$HOME/refs/eSim:/oracle/eSim:ro" \
    -v "$HOME/esimtm-debcache:/oracle/debs:ro" esimtm/full-24.04:d86c189 bash -c '
echo "=== run 1"; bash /oracle/eval/oracle.sh 2>/tmp/e1; echo
echo "=== run 2"; bash /oracle/eval/oracle.sh 2>/tmp/e2; echo
echo "=== run 2 stderr tail"; tail -n 40 /tmp/e2'
