#!/usr/bin/env bash
# id: HO4
# desc: No gcc on PATH (the gcc package removed; make and the rest of the toolchain stay).
# source: https://github.com/FOSSEE/eSim/issues/648 ("the eSim.exe launcher fails to compile
#         when no gcc is on PATH", Windows build)
# emulated: partly. Linux equivalent: dpkg removes the `gcc` package (the /usr/bin/gcc link);
#         make, g++ and the gcc-13 compiler driver under its versioned name remain.
set -eu
sudo dpkg -r --force-depends gcc > /dev/null 2>&1
hash -r
if command -v gcc >/dev/null; then exit 1; fi
command -v make >/dev/null
