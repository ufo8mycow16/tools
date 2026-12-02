# Virtual 3D printer (Dec 2026, first used for Glen's TOS phaser rifle)

Slices a part, then "prints" it layer by layer against the design to find what would go wrong before the real
printer does: **missing** bits (design not printed), **overhangs** (plastic laid on thin air), **floating islands**
(things that start mid-air), plus support use, time and grams. Writes a report + preview STLs + close-up pictures.

Glen's printer: **Bambu Lab H2D**. Two slicers:
- **Real Bambu Studio engine** (`--bambu settings.json`) - Bambu Studio 02.09.02.62's own slicing code, built headless
  as `bbs_slice` (see `bbs_slice/`). Settings = the `Metadata/project_settings.config` inside any `.gcode.3mf` Glen
  slices, so it's exactly his settings. Matches his slicer's G-code (checked on the phaser rifle's coil insert).
- Stand-in: PrusaSlicer (apt) with the Bambu H2D profiles mapped over (`bambu2prusa.py`, `bbl_profiles.py`). Use only
  if `bbs_slice` isn't built.

## Use
    # QUICK time + grams only (~4 s a part, same real engine, no virtual print):
    python3 vtime.py part.stl [more.stl ...] --bambu project_settings.config [--supports]
    # real engine (best):
    python3 vprint.py part.stl --bambu project_settings.config [--rotate rx,ry,rz] [--supports] [--buildplate-only] [--set key=value] --out dir
    # check Glen's own sliced plate (.gcode.3mf) against the STLs:
    python3 vprint_plate.py plate.gcode.3mf --stl-dir DIR [--only names] --out dir

## Build bbs_slice
Glen supplies the source tarball (BambuStudio-02_09_02_62_tar.gz - from Bambu's GitHub; Bambu Studio is AGPL).
    sh bbs_slice/build_bbs_slice.sh BambuStudio-02_09_02_62_tar.gz /home/claude/bbs
    export BBS_SLICE=/home/claude/bbs/BambuStudio-02.09.02.62/build/src/bbs_slice
    export BBS_RESOURCES=/home/claude/bbs/BambuStudio-02.09.02.62/resources
~45 min on 2 cores. Notes: the GUI isn't built (Bambu's own CLI needs it); `main.cpp` drives libslic3r directly -
loads the settings key by key (Bambu's static defaults leave some choice-list settings without their name table, which
crashes `load_from_json`; `main.cpp` fills them in), centres the model on the bed, slices, writes G-code.
`stubs.cpp` stubs out the network code. Output path must be absolute. ~16 s for a 200 mm part.

## Files
- `vtime.py` - quick estimate: slices with bbs_slice and reads Bambu's own time/weight from the G-code.
- `vprint.py` - single part: slice, virtual print, problems, previews. `analyze()` is shared.
- `vprint_plate.py` - Glen's real plates (.gcode.3mf): reads Bambu G-code, finds each object, lines the STL up with it (any angle), checks each.
- `bambu_gcode.py` - Bambu G-code reader (features, arcs, object labels, .gcode.3mf contents).
- `vrender.py` - preview renderer (body / red missing / orange overhang / magenta floating / grey support).
- `bambu2prusa.py`, `bbl_profiles.py` - stand-in slicer profiles (BBL_PROFILES = Bambu's resources/profiles/BBL).

Memory: the virtual print of a 200 mm part needs ~3 GB; don't run it while compiling.
