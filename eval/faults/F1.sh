#!/usr/bin/env bash
# id: F1
# desc: ngspice removed: the NGHDL build binary and the /usr/bin/ngspice symlink to it.
# source: CosimConfig.py:88-99 (every place ngspice_binary() resolves); install-nghdl.sh:356 (the symlink)
# emulated: no
set -eu
rm -f "$HOME/nghdl-simulator/install_dir/bin/ngspice"
sudo rm -f /usr/bin/ngspice
hash -r
if command -v ngspice; then exit 1; fi
