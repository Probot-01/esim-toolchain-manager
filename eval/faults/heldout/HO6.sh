#!/usr/bin/env bash
# id: HO6
# desc: GHDL is not installed at all (the NGHDL install stopped before its GHDL step).
# source: https://forums.fossee.in/question/1462/ ("unable to install eSim 2.0 on ubuntu
#         20.04": the NGHDL install fails with "E: Package 'gnat-5' has no installation
#         candidate"). The forum was unreachable on 2026-11-22 (connection refused); the
#         title and error text are from the search engine's copy of the page.
# emulated: partly. Today's installer gets GHDL from apt; this removes every GHDL package.
set -eu
sudo dpkg -r --force-depends ghdl-gcc ghdl-llvm ghdl-common > /dev/null 2>&1 || true
hash -r
if command -v ghdl >/dev/null; then exit 1; fi
