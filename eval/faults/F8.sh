#!/usr/bin/env bash
# id: F8
# desc: NGHDL_HOME removed from ~/.nghdl/config.ini while apt ngspice is on PATH (CosimConfig fallback).
# source: CosimConfig.py:94-99 (no NGHDL_HOME -> shutil.which('ngspice')); install-nghdl.sh:353-356
# emulated: no. apt ngspice 42 replaces the /usr/bin/ngspice symlink; the NGHDL build
#         itself stays on disk.
set -eu
sudo apt-get install -y -qq /oracle/debs/ngspice_42+ds-3build1_amd64.deb > /dev/null
sed -i '/^NGHDL_HOME = /d' "$HOME/.nghdl/config.ini"
if grep -q '^NGHDL_HOME' "$HOME/.nghdl/config.ini"; then exit 1; fi
if readlink -f "$(command -v ngspice)" | grep -q nghdl-simulator; then exit 1; fi
