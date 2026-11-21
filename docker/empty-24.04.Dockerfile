# Clean Ubuntu 24.04 with a non-root sudo user. Baseline for "nothing installed".
FROM ubuntu:24.04

ARG ESIM_SHA=d86c1891b4e1aced7ce84b910d6fba17025bd87c
LABEL org.opencontainers.image.title="esimtm/empty-24.04" \
      io.esimtm.esim-sha="${ESIM_SHA}"

# apt lists are kept on purpose in every image: the fixture corpus records
# `apt-cache policy`, which needs them to show real Candidate versions.
ENV DEBIAN_FRONTEND=noninteractive \
    LC_ALL=C.UTF-8 \
    LANG=C.UTF-8

# The stock image ships a uid-1000 user `ubuntu`; drop it so `esim` gets 1000.
RUN apt-get update \
 && apt-get install -y --no-install-recommends sudo ca-certificates \
 && (id -u ubuntu >/dev/null 2>&1 && userdel -r ubuntu || true) \
 && useradd -m -s /bin/bash esim \
 && echo 'esim ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/esim \
 && chmod 0440 /etc/sudoers.d/esim

USER esim
WORKDIR /home/esim
