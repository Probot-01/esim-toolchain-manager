#!/usr/bin/env bash
# id: F10
# desc: A tool removed after a recorded install (stale state): verilator uninstalled.
# source: install-nghdl.sh:188-189 (verilator comes from apt); ToolchainCheck.py:249-261
# emulated: no
set -eu
sudo dpkg -r verilator > /dev/null
hash -r
if command -v verilator; then exit 1; fi
