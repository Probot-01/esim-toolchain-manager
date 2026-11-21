#!/usr/bin/env bash
# id: F11
# desc: The ivlng code model (ivlng.so and ivlng.vpi) truncated to half its size.
# source: ToolchainCheck.py:184-194 (doctor checks only that ivlng* exists);
#         library/cosim/INSTALL_SUBSTRATE.md section 1
# emulated: no
set -eu
d="$HOME/nghdl-simulator/install_dir/lib/ngspice"
for f in "$d/ivlng.so" "$d/ivlng.vpi"; do
    sz=$(stat -c %s "$f")
    truncate -s $((sz / 2)) "$f"
done
