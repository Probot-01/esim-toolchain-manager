#!/usr/bin/env bash
# id: H1
# desc: Healthy plus a harmless extra ngspice copy in /opt/extra-ngspice, not on PATH.
# source: CosimConfig.py:88-99 (ngspice_binary only looks at ESIM_NGSPICE, NGHDL_HOME and PATH)
# emulated: no
set -eu
sudo mkdir -p /opt/extra-ngspice
sudo cp "$HOME/nghdl-simulator/install_dir/bin/ngspice" /opt/extra-ngspice/ngspice
