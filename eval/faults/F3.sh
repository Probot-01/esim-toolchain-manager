#!/usr/bin/env bash
# id: F3
# desc: ghdl-mcode installed (what `apt install ghdl` pulls); the /usr/bin/ghdl wrapper then picks mcode.
# source: nghdl/install-nghdl-scripts/GHDL-BACKEND-26.04.md:46-59 (meta-package picks ghdl-mcode;
#         the wrapper order is mcode -> gcc -> llvm); install-nghdl.sh:227-229
# emulated: no. On 24.04 the wrapper (/usr/bin/ghdl, from ghdl-common) checks for an
#         executable /usr/bin/ghdl-mcode first, so installing the ghdl-mcode .deb is
#         enough. No update-alternatives is involved.
set -eu
sudo apt-get install -y -qq /oracle/debs/ghdl-mcode_4.1.0+dfsg-0ubuntu2.1_amd64.deb > /dev/null
ghdl --version | grep -qi mcode
