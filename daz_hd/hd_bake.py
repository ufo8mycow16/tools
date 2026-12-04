#!/usr/bin/env python3
"""Daz HD detail (.dhdm) -> a tangent-space normal map for the game mesh - our own code, no Daz (Dec 2026).

  python3 hd_bake.py FIGURE.dsf UVSET.dsf HD.dhdm OUT.png --tile 0 --mats Face,Lips,Ears,EyeSocket
        [--morph a.dsf ...] [--levels 5] [--size 4096] [--pad 2] [--flip-green]

How: the figure's base mesh (plus any shape morphs - the character's head/body shapes and the HD morph's own
base part) is smoothed one level at a time with Catmull-Clark (Pixar's published rules, edges-only boundaries as
Daz's Genesis 8 uses). After each level, that level's pushes from the .dhdm (dhdm.py) are added to the detailed
copy only, in each quarter's own frame. A second, undetailed copy is smoothed alongside. At the last level every
little quad's detailed normal is expressed in the smooth surface's UV frame (tangent = +U, bitangent = +V) and
written into the texture tile, texel by texel (inverse-bilinear inside each base face's UV quad).

Only the chosen materials (plus `--pad` rings of neighbouring faces, so the smoothing near the edge of the
patch is right) are processed - the whole body at level 5 is ~16 million quads, too much for one go.
"""
import argparse
import gzip
import json
import time

import numpy as np
from PIL import Image

import dhdm

C = dhdm.C


def load(p):
    b = open(p, "rb").read()
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    return json.loads(b)


def log(*a):
    print("[%6.1fs]" % (time.time() - T0), *a, flush=True)


# ---------------------------------------------------------------- mesh + morphs + UVs

def read_figure(fig, uvset, morphs):
    g = load(fig)["geometry_library"][0]
    V = np.array(g["vertices"]["values"], np.float64)
    P = np.array(g["polylist"]["values"], np.int64)
    mats = g["polygon_material_groups"]["values"]
    quads = P[:, 2:6]
    for m in morphs:
        for mod in load(m).get("modifier_library", []):
            d = mod.get("morph", {}).get("deltas", {}).get("values", [])
            if d:
                d = np.array(d, np.float64)
                V[d[:, 0].astype(int)] += d[:, 1:4]
                log("morph", mod["id"], len(d), "deltas")
    uv = load(uvset)["uv_set_library"][0]
    UV = np.array(uv["uvs"]["values"], np.float64)
    quv = quads.copy()
    for p, v, u in uv["polygon_vertex_indices"]:
        row = quv[p]
        row[np.where(quads[p] == v)[0][0]] = u
    return V, quads, P[:, 1], mats, UV[quv]           # face corner UVs: (F, 4, 2)


def pick_faces(quads, matidx, mats, names, pad):
    want = np.isin(matidx, [mats.index(n) for n in names])
    core = want.copy()
    for _ in range(pad):
        verts = np.unique(quads[want])
        want = want | np.isin(quads, verts).any(1)
    return np.where(want)[0], core


# ---------------------------------------------------------------- Catmull-Clark on per-face grids

def refine(P, G):
    """One Catmull-Clark step. P (Nv,3); G (F, n+1, n+1) vertex ids per base face (row j = v, column i = u).
    Returns P2, G2 (F, 2n+1, 2n+1). Old vertices keep their ids."""
    F, m = G.shape[0], G.shape[1] - 1
    Nv = len(P)
    a, b, c, d = G[:, :-1, :-1], G[:, :-1, 1:], G[:, 1:, 1:], G[:, 1:, :-1]
    Q = np.stack([a, b, c, d], -1).reshape(-1, 4)
    M = len(Q)
    FP = P[Q].mean(1)
    e0 = np.concatenate([Q[:, 0], Q[:, 1], Q[:, 2], Q[:, 3]])
    e1 = np.concatenate([Q[:, 1], Q[:, 2], Q[:, 3], Q[:, 0]])
    ef = np.tile(np.arange(M), 4)
    lo, hi = np.minimum(e0, e1), np.maximum(e0, e1)
    key = lo * Nv + hi
    ukey, inv = np.unique(key, return_inverse=True)
    E = len(ukey)
    ea, eb = ukey // Nv, ukey % Nv
    cnt = np.bincount(inv, minlength=E)
    fsum = np.stack([np.bincount(inv, FP[ef, k], E) for k in range(3)], 1)
    mid = (P[ea] + P[eb]) * 0.5
    EP = np.where((cnt == 2)[:, None], (P[ea] + P[eb] + fsum) / 4.0, mid)
    # vertex points
    bnd = cnt == 1
    val = np.bincount(np.concatenate([ea, eb]), minlength=Nv).astype(np.float64)
    nfc = np.bincount(Q.ravel(), minlength=Nv).astype(np.float64)
    qs = np.stack([np.bincount(Q.ravel(), np.repeat(FP[:, k], 4), Nv) for k in range(3)], 1)
    rs = np.stack([np.bincount(np.concatenate([ea, eb]), np.concatenate([mid[:, k], mid[:, k]]), Nv)
                   for k in range(3)], 1)
    bcount = np.bincount(np.concatenate([ea[bnd], eb[bnd]]), minlength=Nv)
    bsum = np.stack([np.bincount(np.concatenate([ea[bnd], eb[bnd]]),
                                 np.concatenate([P[eb[bnd], k], P[ea[bnd], k]]), Nv) for k in range(3)], 1)
    used = val > 0
    n = np.maximum(val, 1)[:, None]
    Qa = qs / np.maximum(nfc, 1)[:, None]
    Ra = rs / n
    VP = P.copy()
    inner = used & (bcount == 0)
    VP[inner] = ((Qa + 2 * Ra + (n - 3) * P) / n)[inner]
    b2 = bcount == 2
    VP[b2] = ((6 * P + bsum) / 8.0)[b2]
    # new grid
    G2 = np.empty((F, 2 * m + 1, 2 * m + 1), np.int64)
    G2[:, ::2, ::2] = G
    G2[:, 1::2, 1::2] = (Nv + np.arange(M)).reshape(F, m, m)
    def eid(x, y):
        k = np.minimum(x, y) * Nv + np.maximum(x, y)
        return Nv + M + np.searchsorted(ukey, k)
    G2[:, ::2, 1::2] = eid(G[:, :, :-1], G[:, :, 1:])        # along u
    G2[:, 1::2, ::2] = eid(G[:, :-1, :], G[:, 1:, :])        # along v
    return np.concatenate([VP, FP, EP]), G2


def grid_derivs(P, G):
    """dP/du, dP/dv at every grid point (central differences inside the face grid), per unit of the face's u,v."""
    X = P[G]                                                   # (F, n+1, n+1, 3)
    n = G.shape[1] - 1
    du = np.empty_like(X)
    dv = np.empty_like(X)
    du[:, :, 1:-1] = (X[:, :, 2:] - X[:, :, :-2]) * (n / 2.0)
    du[:, :, 0] = (X[:, :, 1] - X[:, :, 0]) * n
    du[:, :, -1] = (X[:, :, -1] - X[:, :, -2]) * n
    dv[:, 1:-1] = (X[:, 2:] - X[:, :-2]) * (n / 2.0)
    dv[:, 0] = (X[:, 1] - X[:, 0]) * n
    dv[:, -1] = (X[:, -1] - X[:, -2]) * n
    return du, dv


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def apply_edits(P, G, ed, sub_of, normal_sign):
    """Add one level's pushes (dhdm.read entry) to P in place."""
    f = sub_of[ed["face"]]
    keep = f >= 0
    f, gi, gj, k, vec = f[keep], ed["gi"][keep], ed["gj"][keep], ed["quarter"][keep].astype(int), ed["vec"][keep]
    du, dv = grid_derivs(P, G)
    pu, pv = du[f, gj, gi], dv[f, gj, gi]
    N = unit(np.cross(pu, pv)) * normal_sign
    dz = C[(k + 1) % 4] - C[k]
    dx = C[(k - 1) % 4] - C[k]
    Zw = unit(dz[:, :1] * pu + dz[:, 1:] * pv)
    Xw = unit(dx[:, :1] * pu + dx[:, 1:] * pv)
    w = vec[:, :1] * Xw + vec[:, 1:2] * N + vec[:, 2:3] * Zw
    # A point shared by several quarters (seams, face edges, corners) is stored once per quarter, each copy holding
    # that quarter's SHARE of the push (a seam point carries half in each, a 4-way corner a quarter) - so they add up.
    vid = G[f, gj, gi]
    np.add.at(P, vid, w)
    return keep.sum()


# ---------------------------------------------------------------- bake

def bake(Pd, Ps, G, fuv, core_mask, tile, size, flip_green):
    n = G.shape[1] - 1
    dud, dvd = grid_derivs(Pd, G)
    dus, dvs = grid_derivs(Ps, G)
    Nd = unit(np.cross(dud, dvd))
    Ns = unit(np.cross(dus, dvs))
    out = np.zeros((size, size, 3), np.float32)
    got = np.zeros((size, size), bool)
    t = np.linspace(0, 1, n + 1)
    uu, vv = np.meshgrid(t, t)                                 # [j, i]
    for fi in np.where(core_mask)[0]:
        c = fuv[fi] - [tile, 0]                                # corner UVs (4,2): 0 (u0,v0) 1 (u1,v0) 2 (u1,v1) 3 (u0,v1)
        # UV derivatives of the bilinear face map at each grid point
        dUVdu = (1 - vv)[..., None] * (c[1] - c[0]) + vv[..., None] * (c[2] - c[3])
        dUVdv = (1 - uu)[..., None] * (c[3] - c[0]) + uu[..., None] * (c[2] - c[1])
        J = np.stack([dUVdu, dUVdv], -1)                       # [j,i, uv, (du,dv)]
        Ji = np.linalg.inv(J)
        PU = dus[fi] * Ji[..., 0, 0, None] + dvs[fi] * Ji[..., 1, 0, None]
        PV = dus[fi] * Ji[..., 0, 1, None] + dvs[fi] * Ji[..., 1, 1, None]
        N = Ns[fi]
        T = unit(PU - (PU * N).sum(-1, keepdims=True) * N)
        B = unit(PV - (PV * N).sum(-1, keepdims=True) * N - (PV * T).sum(-1, keepdims=True) * T)
        nd = Nd[fi]
        tn = np.stack([(nd * T).sum(-1), (nd * B).sum(-1), (nd * N).sum(-1)], -1)   # (n+1, n+1, 3)
        # texels inside this face's UV quad
        lo = np.floor(c.min(0) * size).astype(int) - 1
        hi = np.ceil(c.max(0) * size).astype(int) + 1
        xs = np.arange(max(lo[0], 0), min(hi[0], size))
        ys = np.arange(max(lo[1], 0), min(hi[1], size))
        if len(xs) == 0 or len(ys) == 0:
            continue
        X, Y = np.meshgrid((xs + 0.5) / size, (ys + 0.5) / size)
        s, r, ok = inv_bilinear(X, Y, c)
        if not ok.any():
            continue
        si = s[ok] * n
        ri = r[ok] * n
        i0 = np.clip(np.floor(si).astype(int), 0, n - 1)
        j0 = np.clip(np.floor(ri).astype(int), 0, n - 1)
        fs, fr = (si - i0)[:, None], (ri - j0)[:, None]
        val = (tn[j0, i0] * (1 - fs) * (1 - fr) + tn[j0, i0 + 1] * fs * (1 - fr)
               + tn[j0 + 1, i0 + 1] * fs * fr + tn[j0 + 1, i0] * (1 - fs) * fr)
        py = (size - 1 - (ys[None, :].repeat(len(xs), 0).T))[ok]   # image rows go down, V goes up
        px = xs[None, :].repeat(len(ys), 0)[ok]
        out[py, px] = unit(val)
        got[py, px] = True
    if flip_green:
        out[..., 1] *= -1
    img = np.where(got[..., None], out * 0.5 + 0.5, np.array([0.5, 0.5, 1.0]))
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), got


def inv_bilinear(X, Y, c):
    """(s, t) with bilinear(c, s, t) = (X, Y); c corners 0 (0,0) 1 (1,0) 2 (1,1) 3 (0,1). ok = inside the quad."""
    p = np.stack([X, Y], -1)
    a, b, cc, d = c
    e, f, g = b - a, d - a, a - b + cc - d
    h = p - a
    cross = lambda u, v: u[..., 0] * v[..., 1] - u[..., 1] * v[..., 0]
    k2 = cross(g, f)
    k1 = cross(e, f) + cross(h, g)
    k0 = cross(h, e)
    if abs(k2) < 1e-12:
        t = -k0 / k1
    else:
        w = k1 * k1 - 4 * k0 * k2
        w = np.sqrt(np.maximum(w, 0))
        t1 = (-k1 - w) / (2 * k2)
        t2 = (-k1 + w) / (2 * k2)
        t = np.where((t1 >= -1e-6) & (t1 <= 1 + 1e-6), t1, t2)
    den = e[0] + g[0] * t
    den2 = e[1] + g[1] * t
    s = np.where(np.abs(den) > np.abs(den2), (h[..., 0] - f[0] * t) / np.where(den == 0, 1, den),
                 (h[..., 1] - f[1] * t) / np.where(den2 == 0, 1, den2))
    eps = 1e-6
    ok = (s >= -eps) & (s <= 1 + eps) & (t >= -eps) & (t <= 1 + eps)
    return np.clip(s, 0, 1), np.clip(t, 0, 1), ok


# ---------------------------------------------------------------- main

def main():
    global T0
    T0 = time.time()
    ap = argparse.ArgumentParser()
    ap.add_argument("figure"); ap.add_argument("uvset"); ap.add_argument("dhdm"); ap.add_argument("out")
    ap.add_argument("--tile", type=int, default=0)
    ap.add_argument("--mats", default="Face,Lips,Ears,EyeSocket")
    ap.add_argument("--morph", action="append", default=[])
    ap.add_argument("--levels", type=int, default=5)
    ap.add_argument("--size", type=int, default=4096)
    ap.add_argument("--pad", type=int, default=2)
    ap.add_argument("--flip-green", action="store_true")
    ap.add_argument("--normal-sign", type=float, default=1.0)
    a = ap.parse_args()

    V, quads, matidx, mats, fuv = read_figure(a.figure, a.uvset, a.morph)
    faces, core = pick_faces(quads, matidx, mats, a.mats.split(","), a.pad)
    log("faces", len(faces), "(core", core.sum(), ")")
    sub_of = -np.ones(len(quads), np.int64)
    sub_of[faces] = np.arange(len(faces))
    # local vertex numbering for the patch
    used = np.unique(quads[faces])
    remap = -np.ones(len(V), np.int64)
    remap[used] = np.arange(len(used))
    q = remap[quads[faces]]
    G = np.stack([np.stack([q[:, 0], q[:, 1]], 1), np.stack([q[:, 3], q[:, 2]], 1)], 1)   # (F,2,2) [j][i]
    Pd = V[used].copy()
    Ps = Pd.copy()
    edits = dhdm.read(a.dhdm, a.levels)
    for L in range(1, a.levels + 1):
        Pd, G2 = refine(Pd, G)
        Ps, _ = refine(Ps, G)
        G = G2
        if L in edits:
            k = apply_edits(Pd, G, edits[L], sub_of, a.normal_sign)
            log("level", L, "quads", G.shape[0] * (G.shape[1] - 1) ** 2, "pushes", k)
    move = np.linalg.norm(Pd - Ps, axis=1)
    log("detail movement: mean %.4f  max %.4f (figure units, cm)" % (move.mean(), move.max()))
    img, got = bake(Pd, Ps, G, fuv[faces], core[faces], a.tile, a.size, a.flip_green)
    Image.fromarray(img).save(a.out)
    log("wrote", a.out, "covered %.1f%% of the tile" % (100 * got.mean()))


if __name__ == "__main__":
    main()
