#!/bin/sh
# Build bbs_slice (Bambu Studio's real slicing engine, headless) from Glen's Bambu Studio source tarball.
# usage: sh build_bbs_slice.sh BambuStudio-02_09_02_62_tar.gz [workdir=/home/claude/bbs]
# About 45 minutes on 2 cores (Ubuntu 24.04). Then: export BBS_SLICE=<workdir>/<src>/build/src/bbs_slice
set -e
TGZ="$1"; WORK="${2:-/home/claude/bbs}"; HERE="$(cd "$(dirname "$0")" && pwd)"
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q libboost-all-dev libtbb-dev libcgal-dev libopenvdb-dev \
  libnlopt-dev libnlopt-cxx-dev libeigen3-dev libcurl4-openssl-dev libssl-dev libglew-dev libglfw3-dev libcereal-dev \
  libexpat1-dev libpng-dev libopencv-dev libassimp-dev libocct-data-exchange-dev libocct-modeling-algorithms-dev \
  libocct-foundation-dev libocct-modeling-data-dev libfreetype-dev libgmp-dev libmpfr-dev libnoise-dev libjpeg-dev \
  libtiff-dev libdbus-1-dev ninja-build libqhull-dev zlib1g-dev
# Bambu's code expects these names (their own bundled deps): point them at the system ones
sudo ln -sfn /usr/include/opencv4/opencv2 /usr/include/opencv2
echo "INPUT(-lopencv_core -lopencv_imgproc -lopencv_imgcodecs -lopencv_photo -lopencv_features2d -lopencv_calib3d -lopencv_flann -lopencv_highgui -lopencv_videoio)" | sudo tee /usr/local/lib/libopencv_world.so >/dev/null
sudo ar rcs /usr/local/lib/libcereal.a      # cereal is header-only here
mkdir -p "$WORK"; cd "$WORK"; tar -xzf "$TGZ"; SRC="$(ls -d BambuStudio-*/ | head -1)"; cd "$SRC"
# no GUI: skip the ffmpeg copy step, add our driver (network calls stubbed, nothing else changed)
sed -i 's/if (NOT APPLE AND NOT FLATPAK)$/if (NOT APPLE AND NOT FLATPAK AND SLIC3R_GUI)/' src/CMakeLists.txt
grep -q bbs_slice src/CMakeLists.txt || cat >> src/CMakeLists.txt <<EOF

# headless slicer driver (tools/virtual_printer/bbs_slice)
add_executable(bbs_slice $HERE/main.cpp $HERE/stubs.cpp \${CMAKE_CURRENT_SOURCE_DIR}/slic3r/Utils/BBLUtil.cpp)
target_link_libraries(bbs_slice libslic3r cereal OpenSSL::Crypto \${CMAKE_DL_LIBS} -lstdc++ Threads::Threads)
EOF
mkdir -p build; cd build
cmake .. -G Ninja -DCMAKE_BUILD_TYPE=Release -DSLIC3R_GUI=OFF -DSLIC3R_STATIC=OFF -DLINUX_CLI_COMPILE=ON -DSLIC3R_PCH=OFF \
  -DSLIC3R_FHS=ON -DLIBNOISE_INCLUDE_DIR=/usr/include/libnoise -DLIBNOISE_LIBRARY=/usr/lib/libnoise.so
ninja -j"$(nproc)" bbs_slice
echo "built: $(pwd)/src/bbs_slice"
