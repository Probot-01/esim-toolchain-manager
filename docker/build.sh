#!/usr/bin/env bash
# Build the esimtm reference images. Usage: docker/build.sh [image ...]
# Images: empty-24.04 empty-26.04 analog-24.04 full-24.04 (default: all).
# Tags are esimtm/<image>:<short eSim SHA>; build times go to docker/build-times.txt.
set -euo pipefail

ESIM_SHA=d86c1891b4e1aced7ce84b910d6fba17025bd87c
TAG=${ESIM_SHA:0:7}
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
images=("$@")
[ ${#images[@]} -gt 0 ] || images=(empty-24.04 empty-26.04 analog-24.04 full-24.04)

for img in "${images[@]}"; do
    start=$SECONDS
    echo ">>> building esimtm/$img:$TAG"
    docker build \
        --build-arg ESIM_SHA="$ESIM_SHA" \
        --build-arg BASE="esimtm/empty-24.04:$TAG" \
        -t "esimtm/$img:$TAG" \
        -f "$here/$img.Dockerfile" "$here"
    secs=$((SECONDS - start))
    size=$(docker image inspect -f '{{.Size}}' "esimtm/$img:$TAG")
    printf '%s\t%ss\t%s MB\n' "$img" "$secs" "$((size / 1000000))" | tee -a "$here/build-times.txt"
done
