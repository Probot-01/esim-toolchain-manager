#!/usr/bin/env bash
# id: F13
# desc: PyQt6.QtSvg missing from eSim's venv (python3-pyqt6.qtsvg removed).
# source: install-eSim.sh:880-881 ("PyQt6.QtSvg import failed -- eSim GUI will not start")
# emulated: no. The venv uses system site-packages (install-eSim.sh:846-848), so
#         removing the apt package removes the module from the venv.
set -eu
sudo dpkg -r --force-depends python3-pyqt6.qtsvg > /dev/null 2>&1
if "$HOME/.esim/env/bin/python3" -c 'import PyQt6.QtSvg' 2>/dev/null; then exit 1; fi
