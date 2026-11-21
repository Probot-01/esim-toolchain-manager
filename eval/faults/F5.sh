#!/usr/bin/env bash
# id: F5
# desc: apt iverilog (no libvvp) replaces the source build, and [COSIM] in ~/.nghdl/config.ini points to it.
# source: PACKAGING.md:69 and :350 ("apt's lacks libvvp"); install-nghdl.sh:21-23, :450-457 ([COSIM])
# emulated: no
set -eu
sudo apt-get install -y -qq /oracle/debs/iverilog_12.0-2build2_amd64.deb > /dev/null
rm -rf "$HOME/nghdl-simulator/iverilog"
cfg="$HOME/.nghdl/config.ini"
sed -i -e 's|^IVERILOG = .*|IVERILOG = /usr/bin/iverilog|' \
       -e 's|^VVP = .*|VVP = /usr/bin/vvp|' \
       -e 's|^IVERILOG_LIB = .*|IVERILOG_LIB = /usr/lib/x86_64-linux-gnu|' "$cfg"
grep -q 'IVERILOG = /usr/bin/iverilog' "$cfg"
