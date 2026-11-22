#!/usr/bin/env bash
# id: F6
# desc: A Verilator 4 earlier on PATH (/usr/local/bin) than the apt Verilator 5.
# source: install-eSim.sh:734-736 ("this eSim needs Verilator 5"); install-nghdl.sh:19, :314
# emulated: YES. Building a real 4.x takes too long for a fault case, and no 4.x .deb
#         exists for noble. The shim prints a real Verilator 4.038 --version line and
#         refuses every other invocation with an error, standing in for v4 failing on a
#         v5 build.
#         Not verified with a real 4.x build (none is packaged for 24.04); the gate
#         results for F6 rest on this emulation.
set -eu
shim=$(mktemp)
cat > "$shim" <<'SHIM'
#!/bin/sh
# EMULATED Verilator 4.038 (esimtm fault F6)
case "$1" in
  --version) echo "Verilator 4.038 2020-07-11 rev v4.036-114-g0cd4a57ad"; exit 0 ;;
  --getenv) [ "$2" = VERILATOR_ROOT ] && echo /usr/local/share/verilator; exit 0 ;;
esac
echo "%Error: Verilator 4.038 cannot build this model: eSim's NgVeri flags need Verilator 5 (emulated)" >&2
exit 1
SHIM
sudo install -m 755 "$shim" /usr/local/bin/verilator
hash -r
verilator --version | grep -q '^Verilator 4'
