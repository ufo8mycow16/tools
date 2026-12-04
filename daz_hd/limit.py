"""Catmull-Clark limit positions for a quad mesh held as per-face grids (hd_bake's G layout)."""
import numpy as np


def limit(P, G):
    Q = np.stack([G[:, :-1, :-1], G[:, :-1, 1:], G[:, 1:, 1:], G[:, 1:, :-1]], -1).reshape(-1, 4)
    Nv = len(P)
    # edge neighbours (each interior edge seen from 2 faces) and diagonal corners
    a = Q.ravel()
    nxt = np.roll(Q, -1, 1).ravel()
    prv = np.roll(Q, 1, 1).ravel()
    opp = np.roll(Q, 2, 1).ravel()
    def acc(idx, val):
        return np.stack([np.bincount(idx, val[:, k], Nv) for k in range(3)], 1)
    Esum = (acc(a, P[nxt]) + acc(a, P[prv])) / 2.0          # each edge neighbour twice (interior)
    Fsum = acc(a, P[opp])
    nf = np.bincount(a, minlength=Nv).astype(float)
    # boundary detection: edges used once
    e0 = np.concatenate([Q[:, i] for i in range(4)]); e1 = np.concatenate([Q[:, (i + 1) % 4] for i in range(4)])
    key = np.minimum(e0, e1) * Nv + np.maximum(e0, e1)
    uk, cnt = np.unique(key, return_counts=True)
    bk = uk[cnt == 1]
    ba, bb = bk // Nv, bk % Nv
    bc = np.bincount(np.concatenate([ba, bb]), minlength=Nv)
    bs = acc(np.concatenate([ba, bb]), P[np.concatenate([bb, ba])])
    n = np.maximum(nf, 1)[:, None]                          # valence = faces for interior
    L = (n * n * P + 4 * Esum + Fsum) / (n * (n + 5))
    out = P.copy()
    inner = (nf > 0) & (bc == 0)
    out[inner] = L[inner]
    b2 = bc == 2
    out[b2] = ((4 * P + bs) / 6.0)[b2]
    return out
