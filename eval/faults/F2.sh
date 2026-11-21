#!/usr/bin/env bash
# id: F2
# desc: An old mcode GHDL in /usr/local/bin shadows the apt (gcc/llvm) ghdl on PATH.
# source: install-eSim.sh:794-797 ("Old nghdl (eSim <= 2.5) compiled GHDL from source into
#         /usr/local -- typically the mcode backend. /usr/local/bin shadows /usr/bin in PATH")
# emulated: partly. The mcode binary comes from Ubuntu's ghdl-mcode 4.1.0 .deb, not an old
#         source build. Only its binary goes to /usr/local/bin/ghdl; its runtime
#         libraries go to /usr/lib/ghdl/mcode, where that binary looks for them. The
#         ghdl-mcode package is NOT installed, so /usr/bin/ghdl (the wrapper) still
#         picks gcc.
set -eu
x=$(mktemp -d)
dpkg-deb -x /oracle/debs/ghdl-mcode_4.1.0+dfsg-0ubuntu2.1_amd64.deb "$x"
sudo cp -r "$x/usr/lib/ghdl/mcode" /usr/lib/ghdl/
sudo install -m 755 "$x/usr/bin/ghdl-mcode" /usr/local/bin/ghdl
hash -r
ghdl --version | grep -qi mcode
/usr/bin/ghdl --version | grep -qi gcc
