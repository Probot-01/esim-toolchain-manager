#!/usr/bin/env bash
# id: HO1
# desc: eSim reinstalled in a new location, but ~/.nghdl/config.ini still names the old tree.
# source: https://github.com/FOSSEE/eSim/issues/229 (".nghdl folder does not get overwritten
#         in eSim reinstall", eSim 2.3, Windows 10: NgVeri fails after installing to a new place)
# emulated: partly. Linux equivalent of that report: the simulator build moves to a new home
#         (as a reinstall elsewhere leaves it) and /usr/bin/ngspice is re-linked to it, while
#         the old config.ini, which still points at ~/nghdl-simulator, is left in place.
set -eu
mkdir -p "$HOME/esim-new"
mv "$HOME/nghdl-simulator" "$HOME/esim-new/nghdl-simulator"
sudo ln -sf "$HOME/esim-new/nghdl-simulator/install_dir/bin/ngspice" /usr/bin/ngspice
grep -q "NGHDL_HOME = $HOME/nghdl-simulator$" "$HOME/.nghdl/config.ini"
test ! -e "$HOME/nghdl-simulator"
