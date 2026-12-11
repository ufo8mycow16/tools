#!/bin/bash
# 3. Patch + build (2-4 h on Glen's 24-thread laptop). Run detached:
#    setsid nohup ~/tools/chromium_ublock/build.sh > ~/chromium-build/build.log 2>&1 < /dev/null &
HERE=$(cd "$(dirname "$0")" && pwd)
cd ~/chromium-build/chromium/src
export PATH=$HOME/chromium-build/depot_tools:$PATH
for p in "$HERE"/patches/*.patch; do
  git apply --check "$p" 2>/dev/null && git apply "$p" && echo "applied $(basename $p)" || echo "already applied or doesn't fit: $(basename $p)"
done
mkdir -p out/Release && cp "$HERE/args.gn" out/Release/args.gn && gn gen out/Release
echo "=== BUILD START $(date)"
nice -n 5 autoninja -C out/Release chrome chrome_sandbox 2>&1 | grep --line-buffered -v "^$"
echo "=== BUILD EXIT ${PIPESTATUS[0]} $(date)"
