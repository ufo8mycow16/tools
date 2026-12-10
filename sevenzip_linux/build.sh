#!/bin/sh
# Rebuilds bin/ from source (Ubuntu 24.04+ / Kubuntu). Needs: build-essential yasm libwxgtk3.2-dev git curl.
#   sh build.sh [workdir]
# Window: p7zip 16.02's wxWidgets port of 7-Zip's own Windows File Manager + GUI, with patches/glen-gui.patch.
# Engine: 7-Zip 26.06 (ip7z/7zip, commit below) as 7z.so, built with Z7_USE_VIRTUAL_DESTRUCTOR_IN_IUNKNOWN so
#         the old window can load it (7-Zip's own switch for p7zip-style plugins).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
W=${1:-/tmp/7zip-build}
ENGINE_COMMIT=d3296e39e1f1f92c7b41c0c3848e65640428d42d   # 7-Zip 26.06 (2026-11-06)
mkdir -p "$W" && cd "$W"

# window
[ -f p7zip16.tar.bz2 ] || curl -L -o p7zip16.tar.bz2 https://sourceforge.net/projects/p7zip/files/p7zip/16.02/p7zip_16.02_src_all.tar.bz2/download
rm -rf p7zip_16.02 && tar -xjf p7zip16.tar.bz2
cd p7zip_16.02
patch -p1 < "$HERE/patches/glen-gui.patch"
make -j"$(nproc)" 7zFM 7zG 7z
cd ..

# engine
if [ ! -d 7zip ]; then git clone https://github.com/ip7z/7zip.git 7zip; fi
git -C 7zip checkout -q "$ENGINE_COMMIT"
( cd 7zip/CPP/7zip/Bundles/Format7zF && rm -rf b && make -j"$(nproc)" -f ../../cmpl_gcc.mak LOCAL_FLAGS="-DZ7_USE_VIRTUAL_DESTRUCTOR_IN_IUNKNOWN" )

# collect
rm -rf "$HERE/bin.new" && mkdir -p "$HERE/bin.new"
cp p7zip_16.02/bin/7zFM_do_not_use "$HERE/bin.new/7zFM"
cp p7zip_16.02/bin/7zG p7zip_16.02/bin/7z "$HERE/bin.new/"
cp 7zip/CPP/7zip/Bundles/Format7zF/b/g/7z.so "$HERE/bin.new/"
cp -rL p7zip_16.02/GUI/Lang "$HERE/bin.new/Lang" && chmod 755 "$HERE/bin.new/Lang"
echo "Built into $HERE/bin.new - check it, then replace bin/ with it."
