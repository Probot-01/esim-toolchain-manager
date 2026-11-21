# Ubuntu 24.04 with eSim installed by its own installer, at the pinned commit:
#   Ubuntu/install-eSim.sh --install, run non-interactively as user esim.
ARG BASE=esimtm/empty-24.04:d86c189
FROM ${BASE}

ARG ESIM_SHA=d86c1891b4e1aced7ce84b910d6fba17025bd87c
LABEL org.opencontainers.image.title="esimtm/full-24.04" \
      io.esimtm.esim-sha="${ESIM_SHA}"

# sudo resets the environment, so without the env_keep line DEBIAN_FRONTEND is
# lost under the installer's `sudo apt-get`. debconf then falls back to its
# Teletype frontend, which reads the installer's stdin and eats the prompt
# answers below. The first build failed at step 9/11 (the IHP prompt) because
# stdin was already at EOF. This changes only the test image, not eSim.
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && echo 'Defaults env_keep += "DEBIAN_FRONTEND"' > /etc/sudoers.d/keep-debian-frontend \
 && chmod 0440 /etc/sudoers.d/keep-debian-frontend

USER esim
# Fetch exactly the pinned commit (shallow), not a moving branch.
RUN git init -q /home/esim/eSim \
 && git -C /home/esim/eSim fetch -q --depth 1 https://github.com/FOSSEE/eSim.git "${ESIM_SHA}" \
 && git -C /home/esim/eSim checkout -q FETCH_HEAD \
 && test "$(git -C /home/esim/eSim rev-parse HEAD)" = "${ESIM_SHA}"

WORKDIR /home/esim/eSim
# Answers for the installer's `read -rp` prompts, in the order they can occur
# (Ubuntu/install-eSim.sh at the pinned SHA):
#   1. setupProxy       :1226 "Is your internet connection behind a proxy?"  -> n
#   2. cleanLegacyEsim  :801  "Remove the /usr/local GHDL?"
#                             (only if /usr/local/bin/ghdl exists; not here)
#   3. installKicad     :897  "Remove it and install KiCad >= N?"
#                             (only if an older KiCad is installed; not here)
#   4. installIhpPdk    :1079 "Install IHP Open PDK for analog IC design?"   -> n
#   5. --uninstall      :1353 confirmation; not on the --install path.
# On a fresh image only 1 and 4 fire, so they get "n"; the extra "n" lines are
# never read. No TTY is needed: ui_detect (:147) probes /dev/tty and falls back
# to plain output. The installer sets NEEDRESTART_MODE=l itself (:1324).
RUN printf 'n\nn\nn\nn\n' | ./Ubuntu/install-eSim.sh --install

# The installer writes /usr/bin/esim; `esim --doctor` runs eSim's toolchain check.
CMD ["esim", "--doctor"]
