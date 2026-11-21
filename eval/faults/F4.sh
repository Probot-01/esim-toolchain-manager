#!/usr/bin/env bash
# id: F4
# desc: ghdl-gcc removed, so ghdl-llvm is the active backend, and its libLLVM soname is missing.
# source: install-nghdl.sh:199-202 (24.04 ghdl-llvm's backend needs libLLVM-18.so.18.1, which
#         noble renamed), :250-258 (the installer adds ghdl-gcc because of it)
# emulated: no. Stock 24.04 is already missing the soname (see fixtures/analog-24.04/
#         ghdl-compile-smoke.json). Removing ghdl-gcc is the only change.
set -eu
sudo dpkg -r ghdl-gcc > /dev/null
ghdl --version | grep -qi llvm
