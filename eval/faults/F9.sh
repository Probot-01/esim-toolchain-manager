#!/usr/bin/env bash
# id: F9
# desc: ~/.esim/config.ini points to an eSim tree that has been deleted.
# source: install-eSim.sh:755-768 (createConfigFile writes eSim_HOME); cleanLegacyEsim
#         (:776-828) calls old eSim-2.* trees "safe to delete"
# emulated: no. The live tree stays where the launcher points. config.ini is rewritten to
#         an old tree (/home/esim/eSim-2.5) that was then deleted, which is what a user
#         gets after deleting the tree they first installed from.
set -eu
sed -i 's|^eSim_HOME = .*|eSim_HOME = /home/esim/eSim-2.5|' "$HOME/.esim/config.ini"
test ! -e /home/esim/eSim-2.5
