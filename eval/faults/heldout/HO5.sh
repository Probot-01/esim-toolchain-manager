#!/usr/bin/env bash
# id: HO5
# desc: hdlparse (eSim's Verilog port parser) missing from eSim's venv.
# source: https://github.com/FOSSEE/eSim/pull/584 ("Fix Flatpak build issues ...": hdlparse does
#         not compile on Python 3.12, so the Flatpak build ended up without it)
# emulated: partly. The package is uninstalled from ~/.esim/env, as a failed pip install
#         leaves it (install-eSim.sh only warns when a pip pin fails, IE:862-866).
set -eu
"$HOME/.esim/env/bin/python3" -m pip uninstall -y -q hdlparse > /dev/null 2>&1
if "$HOME/.esim/env/bin/python3" -c 'import hdlparse' 2>/dev/null; then exit 1; fi
