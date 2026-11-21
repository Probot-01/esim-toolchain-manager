# Ubuntu 24.04 with eSim's external tools but NOT eSim itself:
# KiCad 9 (PPA), Verilator, GHDL (llvm backend), make, gcc.
ARG BASE=esimtm/empty-24.04:d86c189
FROM ${BASE}

ARG ESIM_SHA=d86c1891b4e1aced7ce84b910d6fba17025bd87c
LABEL org.opencontainers.image.title="esimtm/analog-24.04" \
      io.esimtm.esim-sha="${ESIM_SHA}"

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends software-properties-common gpg-agent \
 && add-apt-repository -y ppa:kicad/kicad-9.0-releases \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
        kicad kicad-footprints kicad-libraries kicad-symbols kicad-templates \
        verilator ghdl-llvm make gcc

USER esim
