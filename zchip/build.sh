#!/bin/bash
# Build the Z chip's firmware and write zwire_z_blob.h next to W's config. Keeps a build cache.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cache=${ZWIRE_Z_CACHE:-/home/agent/cache/zwire-z}
mkdir -p "$cache/build" "$cache/ccache"
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e IDF_CCACHE_ENABLE=1 -e CCACHE_DIR=/ccache \
  -v "$here/..":/src -v "$cache/build":/build -v "$cache/ccache":/ccache -w /src/zchip espressif/idf:v5.5 \
  bash -c 'idf.py -B /build -D SDKCONFIG=/build/sdkconfig build'
python3 "$here/gen_blob.py" "$cache/build" "$here/../esphome/zwire_z_blob.h"
ls -l "$cache/build/zwire_z.bin" "$here/../esphome/zwire_z_blob.h"
id=$(sed -n 's/^static const char Z_APP_ID\[\] = "\([0-9a-f]*\)";/\1/p' "$here/../esphome/zwire_z_blob.h")
echo "Z_APP_ID=$id"
