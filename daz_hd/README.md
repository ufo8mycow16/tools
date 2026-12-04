# daz_hd - Daz HD detail into game normal maps (no Daz needed)

Our own reader for Daz's HD morph files (`.dhdm`) and a baker that turns the fine detail
(wrinkles, creases, muscle, knuckles) into tangent-space normal maps a game engine can use.
Written from the files themselves and the public Catmull-Clark subdivision rules - no Daz code.
First used on Mark HD for Genesis 8.1 Male (Dec 2026, the main character of Glen's new game + Vulcan Fury crew).

## Files
- `dhdm.py` - reads a .dhdm: `read(path, max_level)` -> per level, every edited point (face, grid position, quarter, push vector).
- `hd_bake.py` - builds the figure (base mesh + morphs), subdivides it up to the .dhdm's level (5 = 1024 small squares per
  base square), applies the HD pushes, and bakes the difference from the plain subdivided surface into a normal map for one UV tile.
- `combine_nm.py` - lays the character's own normal map (pores, skin grain) over the HD bake (reoriented normal mapping).
- `limit.py` - Catmull-Clark limit positions (an experiment; not needed).

## Use
```
python3 hd_bake.py FIGURE.dsf UVSET.dsf CHAR_HD.dhdm out.png --levels 5 --size 4096 --tile T --mats A,B \
    --morph CHAR_head.dsf --morph CHAR_body.dsf --morph CHAR_HD.dsf
python3 combine_nm.py out.png CHAR_part_NM.tif out_combined.png
```
Run without `python3 -I` (it imports dhdm.py from its own folder). ~15 s per 4K tile at level 5 on 2 cores / 7 GB.

Genesis 8.1 Male tiles: Face/Lips/Ears/EyeSocket 0, Head 1, Body 2, Legs+Toenails 3, Arms+Fingernails 4,
Mouth+Teeth 5, Eyes 6. Output is OpenGL style (green up) - Godot's default; `--flip-green` for DirectX style.

## The .dhdm format (as found)
- Header: u32 0xd0d0d0d0, u32 nLevels, f32 1.0, u32 nLevels. Per level: u32 nFaces, u32 level, u32 nEdits, u32 bytes;
  per face: u32 face, u32 n, then n records of f32 x, code (u16 for levels 1-3, u32 for 4-5), f32 y, f32 z.
- Code: top 4 bits = level+1; below them level+1 base-4 digits ending at bit 7 (u16) / bit 23 (u32).
  First digit = which quarter of the base square (quarter k holds corner k; corners (0,0),(1,0),(1,1),(0,1));
  middle digits = sub-quarters; last digit = corner of the smallest square.
- Vector: y = outward; z = toward corner k+1, x = toward corner k-1 of quarter k (so the frame turns 90 degrees per quarter).
- **A point shared by several quarters (seams, edges, corners) is stored once per quarter, each holding its SHARE -
  add them up** (averaging them gives a waffle pattern).
