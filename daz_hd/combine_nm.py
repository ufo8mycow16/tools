#!/usr/bin/env python3
"""Blend two tangent-space normal maps: the HD bake (forms, wrinkles) under a character's own normal map
(pores, skin grain) - reoriented normal mapping, so the fine detail follows the wrinkles' slopes.

  python3 combine_nm.py HD_BAKE.png CHARACTER_NM.tif OUT.png [--size 4096]
"""
import argparse

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None


def nm(path, size):
    im = Image.open(path).convert("RGB")
    if im.size != (size, size):
        im = im.resize((size, size), Image.LANCZOS)
    n = np.asarray(im, np.float32) / 127.5 - 1.0
    n[..., 2] = np.maximum(n[..., 2], 1e-3)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def rnm(base, detail):
    t = base + np.array([0, 0, 1], np.float32)
    u = detail * np.array([-1, -1, 1], np.float32)
    r = t * (t * u).sum(-1, keepdims=True) / t[..., 2:3] - u
    return r / np.linalg.norm(r, axis=-1, keepdims=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hd"); ap.add_argument("detail"); ap.add_argument("out")
    ap.add_argument("--size", type=int, default=4096)
    a = ap.parse_args()
    out = rnm(nm(a.hd, a.size), nm(a.detail, a.size))
    Image.fromarray((np.clip(out * 0.5 + 0.5, 0, 1) * 255 + 0.5).astype(np.uint8)).save(a.out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
