#!/bin/sh
# Build CascLib (the CASC reader WoW Model Viewer uses) as build/libcasc.so next to casc.py.
# Usage: sh build_casclib.sh <path to casclib source>
#   e.g. the WoW Model Viewer source's ThirdParty/casclib (develop zip, or this repo's tools-wowmodelviewer branch)
set -e
SRC="${1:?give the casclib source folder}"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HERE/build" && cd "$HERE/build"
# CascLib's CMakeLists asks for CMake 3.2; newer CMake needs the policy floor raised
cmake -G Ninja -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCASC_BUILD_SHARED_LIB=ON -DCMAKE_BUILD_TYPE=Release "$SRC"
ninja
ls -la libcasc.so*
