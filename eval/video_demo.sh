#!/usr/bin/env bash
# eval/video_demo.sh (make video-demo): a prepared container for the demo video.
#
# Starts a fresh esimtm/full-24.04 container named esimtm-demo (eSim 2.6 installed by
# its own installer), applies eval fault F3 (ghdl-mcode installed, so /usr/bin/ghdl
# picks the mcode backend and NGHDL breaks), and puts an `esimtm` command on PATH that
# runs this repository (mounted read-only), with the oracle at /oracle/eval/oracle.sh.
# Then it prints how to open a shell in it.
# Stop it with: docker rm -f esimtm-demo
set -eu
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname "$here")
DEBCACHE=${DEBCACHE:-$HOME/esimtm-debcache}
REFS=${ESIM_REFS:-$HOME/refs/eSim}
docker rm -f esimtm-demo > /dev/null 2>&1 || true
docker run -d --name esimtm-demo -v "$repo:/esimtm:ro" -v "$DEBCACHE:/oracle/debs:ro" \
    -v "$REFS:/oracle/eSim:ro" -v "$here:/oracle/eval:ro" \
    -e COLUMNS=100 -e PYTHONDONTWRITEBYTECODE=1 esimtm/full-24.04:d86c189 sleep infinity > /dev/null
docker exec esimtm-demo bash -c '
mkdir -p ~/bin
printf "#!/bin/sh\nPYTHONPATH=/esimtm/src exec python3 -m esimtm \"\$@\"\n" > ~/bin/esimtm
chmod +x ~/bin/esimtm
echo "export PATH=\$HOME/bin:\$PATH" >> ~/.bashrc
bash /esimtm/eval/faults/F3.sh > /tmp/fault.log 2>&1
'
echo "Ready: eSim 2.6 with eval fault F3 (mcode GHDL)."
echo "Open a shell:   docker exec -it esimtm-demo bash"
echo "Then run the commands in dev-notes/video-script.md. Stop: docker rm -f esimtm-demo"
