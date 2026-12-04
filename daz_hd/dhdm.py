#!/usr/bin/env python3
"""Reader for Daz HD morph detail files (.dhdm) - written from the file layout alone, no Daz code (Dec 2026).

Layout (little-endian), worked out from Glen's Mark HD (CHTHDMark.dhdm, 418 MB) - every byte accounted for:
  u32 0xd0d0d0d0, u32 nLevels, f32 1.0, u32 nLevels
  per level:  u32 nFaces, u32 level (1..), u32 nEdits, u32 levelBytes
     per face:  u32 baseFace, u32 n, then n edits
        level <= 3: f32 x, u16 code, f32 y, f32 z   (14 bytes)
        level >= 4: f32 x, u32 code, f32 y, f32 z   (16 bytes)
  code: top 4 bits = level + 1; then a path of level+1 base-4 digits, written so the last digit ends at bit 7
  (u16) / bit 23 (u32). Digit 1 = which quarter of the base quad (quarter k holds corner k; corners 0 (0,0),
  1 (1,0), 2 (1,1), 3 (0,1) in the quad's own u,v); digits 2..level = sub-quarter inside that, same numbering;
  the last digit = a corner of the final little quad. So each quarter carries its own (2^(L-1)+1)^2 grid of
  points; points on the seams between quarters (and between base faces) are stored once per quarter.
  (x, y, z) = the push in that QUARTER's own frame: y along the surface normal, z along the quad's direction from
  corner k towards corner k+1, x towards corner k-1 (k = the quarter). Checked: a seam point stored by two quarters
  has the same y and the same length, with x/z turned 90 degrees between neighbouring quarters.
"""
import struct

import numpy as np

C = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], np.int64)


def read(path, max_level=None):
    """{level: dict(face=int32[E], gi=int32[E], gj=int32[E], quarter=int8[E], vec=float32[E,3])}
    gi, gj = grid position inside the base face at that level (0..2^level, u then v)."""
    out = {}
    with open(path, "rb") as f:
        magic, nlev, one, nlev2 = struct.unpack("<IIfI", f.read(16))
        if magic != 0xD0D0D0D0:
            raise ValueError("not a .dhdm file")
        for _ in range(nlev):
            nf, level, ne, size = struct.unpack("<4I", f.read(16))
            if max_level is not None and level > max_level:
                f.seek(size, 1)
                continue
            raw = f.read(size)
            rec = 14 if level <= 3 else 16
            face = np.empty(ne, np.int32)
            buf = np.empty(ne * rec, np.uint8)
            o = 0
            e = 0
            mv = memoryview(raw)
            for _f in range(nf):
                fi, n = struct.unpack_from("<2I", mv, o)
                o += 8
                face[e:e + n] = fi
                buf[e * rec:(e + n) * rec] = np.frombuffer(mv[o:o + n * rec], np.uint8)
                o += n * rec
                e += n
            assert e == ne and o == size, "layout mismatch"
            r = buf.reshape(ne, rec)
            x = r[:, 0:4].copy().view("<f4")[:, 0]
            if rec == 14:
                code = r[:, 4:6].copy().view("<u2")[:, 0].astype(np.int64)
                payload = code & 0xFF
                width = 8
            else:
                code = r[:, 4:8].copy().view("<u4")[:, 0].astype(np.int64)
                payload = (code >> 8) & 0xFFFF
                width = 16
            y = r[:, rec - 8:rec - 4].copy().view("<f4")[:, 0]
            z = r[:, rec - 4:rec].copy().view("<f4")[:, 0]
            nd = level + 1
            v = payload >> (width - 2 * nd)
            n = 2 ** level
            gi = np.zeros(ne, np.int64)
            gj = np.zeros(ne, np.int64)
            quarter = None
            for d in range(nd):
                dig = (v >> (2 * (nd - 1 - d))) & 3
                if d == 0:
                    quarter = dig.astype(np.int8)
                scale = n >> (d + 1) if d < level else 1
                gi += C[dig, 0] * scale
                gj += C[dig, 1] * scale
            out[level] = dict(face=face, gi=gi.astype(np.int32), gj=gj.astype(np.int32), quarter=quarter,
                              vec=np.stack([x, y, z], 1).astype(np.float32))
    return out


if __name__ == "__main__":
    import sys
    d = read(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None)
    for L, e in d.items():
        print("level", L, "edits", len(e["face"]), "grid max", e["gi"].max(), e["gj"].max(),
              "mean |push|", np.abs(e["vec"]).mean(0))
