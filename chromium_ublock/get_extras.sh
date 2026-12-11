#!/bin/bash
# 2. Fetch the bits that ship inside the package: the latest full uBlock Origin (MV2 .crx,
#    signed by its author) and Google's Widevine module (for Netflix etc., taken from Chrome's .deb).
set -e
cd ~/chromium-build
mkdir -p ubo widevine
V=$(curl -s https://api.github.com/repos/gorhill/uBlock/releases/latest | python3 -c 'import json,sys;print(json.load(sys.stdin)["tag_name"])')
rm -f ubo/*.crx
curl -sL -o ubo/uBlock0_$V.chromium.crx https://github.com/gorhill/uBlock/releases/download/$V/uBlock0_$V.chromium.crx
cd widevine && rm -rf WidevineCdm x
curl -sL -o chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
dpkg-deb -x chrome.deb x && mv x/opt/google/chrome/WidevineCdm . && rm -rf x chrome.deb
echo "uBlock Origin $V + WidevineCdm ready"
