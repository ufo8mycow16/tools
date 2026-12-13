"""One level of Loop subdivision for a skinned WoW mesh part (rounds off the low-poly silhouette), plus
Real-ESRGAN for its textures. Used by wowchar.write_glb. Seams (UV splits) are welded by position so the
smoothing doesn't crack them open; skin weights of new points are the blend of the edge's two ends (top 4)."""
import os, subprocess, tempfile, hashlib
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ESR = '/opt/realesrgan/realesrgan-ncnn-vulkan'


def _blend_weights(J, W, a, b):
    """Skin weights halfway between vertices a and b (arrays), top 4, normalised."""
    n = len(a)
    Jab = np.concatenate([J[a], J[b]], 1)            # (n, 8)
    Wab = np.concatenate([W[a], W[b]], 1) * 0.5
    outJ = np.zeros((n, 4), J.dtype); outW = np.zeros((n, 4), np.float32)
    for i in range(n):
        acc = {}
        for j, w in zip(Jab[i], Wab[i]):
            if w > 0: acc[int(j)] = acc.get(int(j), 0.0) + float(w)
        top = sorted(acc.items(), key=lambda kv: -kv[1])[:4]
        s = sum(w for _, w in top) or 1.0
        for k, (j, w) in enumerate(top):
            outJ[i, k] = j; outW[i, k] = w / s
    return outJ, outW


def subdivide(P, N, UV, J, W, tri):
    P = np.asarray(P, np.float64); tri = np.asarray(tri, np.int64).reshape(-1, 3)
    nv = len(P)
    # weld by position
    key = np.round(P * 2000).astype(np.int64)
    _, weld, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    Pw = P[weld]; nw = len(Pw)
    tw = inv[tri]
    # welded edges -> opposite vertices
    e = np.concatenate([tw[:, [0, 1]], tw[:, [1, 2]], tw[:, [2, 0]]])
    opp = np.concatenate([tw[:, 2], tw[:, 0], tw[:, 1]])
    es = np.sort(e, 1)
    ekey = es[:, 0] * nw + es[:, 1]
    uk, first, cnt = np.unique(ekey, return_inverse=True, return_counts=True)[0], None, None
    uk, einv, ecount = np.unique(ekey, return_inverse=True, return_counts=True)
    # sum of opposite vertices per welded edge
    osum = np.zeros((len(uk), 3)); np.add.at(osum, einv, Pw[opp])
    ea = (uk // nw).astype(np.int64); eb = (uk % nw).astype(np.int64)
    interior = ecount == 2
    emid = np.where(interior[:, None], 0.375 * (Pw[ea] + Pw[eb]) + 0.125 * osum, 0.5 * (Pw[ea] + Pw[eb]))
    # vertex rule
    boundary_e = ~interior
    nb_sum = np.zeros((nw, 3)); val = np.zeros(nw)
    np.add.at(nb_sum, ea, Pw[eb]); np.add.at(nb_sum, eb, Pw[ea]); np.add.at(val, ea, 1); np.add.at(val, eb, 1)
    bsum = np.zeros((nw, 3)); bcnt = np.zeros(nw)
    np.add.at(bsum, ea[boundary_e], Pw[eb[boundary_e]]); np.add.at(bsum, eb[boundary_e], Pw[ea[boundary_e]])
    np.add.at(bcnt, ea[boundary_e], 1); np.add.at(bcnt, eb[boundary_e], 1)
    beta = np.where(val > 3, 3.0 / (8.0 * np.maximum(val, 1)), 3.0 / 16.0)
    Pv = (1 - val * beta)[:, None] * Pw + beta[:, None] * nb_sum
    isb = bcnt > 0
    Pv[isb] = np.where((bcnt[isb] == 2)[:, None], 0.75 * Pw[isb] + 0.125 * bsum[isb], Pw[isb])
    # new vertex set: originals (moved) + one per ORIGINAL (unwelded) edge, so UV seams stay split
    e0 = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    s0 = np.sort(e0, 1); k0 = s0[:, 0] * nv + s0[:, 1]
    uk0, inv0 = np.unique(k0, return_inverse=True)
    a0 = (uk0 // nv).astype(np.int64); b0 = (uk0 % nv).astype(np.int64)
    # each original edge's position = its welded edge's new point
    wkey = np.sort(np.stack([inv[a0], inv[b0]], 1), 1); wk = wkey[:, 0] * nw + wkey[:, 1]
    pos_of = dict(zip(uk.tolist(), range(len(uk))))
    mid_idx = np.array([pos_of.get(int(x), -1) for x in wk])
    Pm = np.where((mid_idx >= 0)[:, None], emid[np.maximum(mid_idx, 0)], 0.5 * (P[a0] + P[b0]))
    newP = np.concatenate([Pv[inv], Pm])
    newUV = np.concatenate([UV, 0.5 * (UV[a0] + UV[b0])]).astype(np.float32)
    Jm, Wm = _blend_weights(J, W, a0, b0)
    newJ = np.concatenate([J, Jm]).astype(J.dtype); newW = np.concatenate([W, Wm]).astype(np.float32)
    m = nv + inv0.reshape(3, -1).T          # (ntri, 3): mid of edge 01, 12, 20
    t0, t1, t2 = tri[:, 0], tri[:, 1], tri[:, 2]
    m01, m12, m20 = m[:, 0], m[:, 1], m[:, 2]
    newT = np.concatenate([np.stack([t0, m01, m20], 1), np.stack([m01, t1, m12], 1),
                           np.stack([m20, m12, t2], 1), np.stack([m01, m12, m20], 1)])
    # smooth normals over welded positions (same winding as the input)
    key2 = np.round(newP * 2000).astype(np.int64)
    _, inv2 = np.unique(key2, axis=0, return_inverse=True); inv2 = inv2.reshape(-1)
    fn = np.cross(newP[newT[:, 1]] - newP[newT[:, 0]], newP[newT[:, 2]] - newP[newT[:, 0]])
    acc = np.zeros((inv2.max() + 1, 3))
    for j in range(3): np.add.at(acc, inv2[newT[:, j]], fn)
    newN = acc[inv2]
    newN /= np.linalg.norm(newN, axis=1, keepdims=True) + 1e-12
    # keep the input's facing (some WoW parts are wound the other way round)
    oldN = np.asarray(N, np.float64)
    if len(oldN) and np.mean(np.sum(newN[:nv] * oldN, 1)) < 0: newN = -newN
    return newP.astype(np.float32), newN.astype(np.float32), newUV, newJ, newW, newT.astype(np.uint32)


def upscale_png(path, maxsize=4096):
    """Real-ESRGAN x4, cached by content, capped at maxsize. Returns the new png path (or the input)."""
    if not os.path.exists(ESR) or os.environ.get('WOW_NO_UPSCALE') == '1':
        return path
    h = hashlib.md5(open(path, 'rb').read()).hexdigest()[:16]
    cache = os.path.join(HERE, 'upscaled_chars'); os.makedirs(cache, exist_ok=True)
    out = os.path.join(cache, h + '.png')
    if not os.path.exists(out):
        im = Image.open(path)
        if max(im.size) >= maxsize:
            return path
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, 'in.png'); im.save(src); dst = os.path.join(td, 'out.png')
            subprocess.run([ESR, '-g', '1', '-i', src, '-o', dst, '-f', 'png', '-n', 'realesrgan-x4plus', '-m', '/opt/realesrgan/models'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not os.path.exists(dst): return path
            up = Image.open(dst)
            if im.mode == 'RGB': up = up.convert('RGB')
            if max(up.size) > maxsize: up.thumbnail((maxsize, maxsize), Image.LANCZOS)
            up.save(out)
    return out
