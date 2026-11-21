#!/usr/bin/env bash
# id: F15
# desc: make removed.
# source: ToolchainCheck.py:263-271; install-nghdl.sh:182
# emulated: no
set -eu
sudo dpkg -r --force-depends make > /dev/null 2>&1
hash -r
if command -v make; then exit 1; fi
