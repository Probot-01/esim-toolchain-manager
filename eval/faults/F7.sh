#!/usr/bin/env bash
# id: F7
# desc: KiCad 10 installed (KiCad 10.0 PPA) over the KiCad 9 eSim installed.
# source: plan decision ("KiCad 10 unsupported"); install-eSim.sh:724 (24.04 targets the
#         kicad-9.0-releases PPA)
# emulated: no. Real KiCad 10.0.8 debs from ppa:kicad/kicad-10.0-releases, downloaded
#         once into the deb cache (see eval/README.md).
set -eu
sudo apt-get install -y -qq /oracle/debs/kicad10/*.deb > /dev/null
kicad-cli version | grep -q '^10\.'
