# Prebuilt Bambu Studio slicing engine (bbs_slice) for virtual_printer
Bambu Studio 02.09.02.62's slicer (AGPL) built headless, with its libraries, the resources it needs and
Glen's H2D print settings. Lets a fresh session get print times in seconds instead of a 45-minute build.

    git clone --depth 1 --branch tools-bbs --single-branch https://github.com/ufo8mycow16/tools /tmp/bbs
    cat /tmp/bbs/*.part* > /tmp/bbs_slice_pkg.tar.xz
    (cd /tmp && sha256sum -c /tmp/bbs/SHA256SUMS)
    tar -xJf /tmp/bbs_slice_pkg.tar.xz -C /home/claude
    source /home/claude/bbs_slice_pkg/env.sh
    python3 <tools repo>/virtual_printer/vtime.py part.stl --bambu $GLEN_SETTINGS
