#!/bin/bash
# 1. Download Chromium's source at a fixed release into ~/chromium-build (about 28 GB, ~15 min).
#    Change TAG to move to a newer Chromium (then re-apply patches/ and check they still fit).
set -e
TAG=${TAG:-154.0.8037.154}
cd ~/chromium-build 2>/dev/null || { mkdir -p ~/chromium-build; cd ~/chromium-build; }
[ -d depot_tools ] || git clone --depth 1 https://chromium.googlesource.com/chromium/tools/depot_tools.git
export PATH=$HOME/chromium-build/depot_tools:$PATH
mkdir -p chromium && cd chromium
cat > .gclient <<G
solutions = [{
  "name": "src",
  "url": "https://chromium.googlesource.com/chromium/src.git@refs/tags/$TAG",
  "managed": False,
  "custom_deps": {},
  "custom_vars": {"checkout_nacl": False, "checkout_pgo_profiles": False},
}]
target_os = ["linux"]
G
gclient sync --no-history --nohooks -j 16
gclient runhooks
