#!/usr/bin/env bash
# id: HO2
# desc: `ngspice` is not on PATH (the /usr/bin/ngspice link is gone); the build and the config stay.
# source: https://forums.spoken-tutorial.org/question/1896/bash-ngspice-command-not-found/
#         ("bash: ngspice: command not found", then missing plot_data_i.txt / plot_data_v.txt)
# emulated: partly. Only the PATH entry is removed; eSim's NGHDL build and ~/.nghdl/config.ini
#         are untouched, so eSim's own resolution (CosimConfig.py:94-98) can still find it.
set -eu
sudo rm -f /usr/bin/ngspice
hash -r
if command -v ngspice >/dev/null; then exit 1; fi
