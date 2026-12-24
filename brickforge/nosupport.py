"""Puts every part in the position it prints in without supports.

supports.json (made by support_check/run_all.py + make_table.py) says what each part needs:
  "t"  turn it (maybe tipped 45 degrees), maybe shave a sliver off the bottom, maybe fill small gaps to the bed
  "c"  cut it in two flat halves to glue together
  "s"  nothing helps - needs supports (still turned the way that needs least)
Parts that aren't listed print as they are."""
import json, os, re, sys
import numpy as np

WAYS = {"up": (2, 1), "down": (2, -1), "front": (1, 1), "back": (1, -1), "left": (0, 1), "right": (0, -1)}
OTHER = {"up": "down", "front": "back", "left": "right"}
_table = None


def table():
    global _table
    if _table is None:
        _table = {}
        here = os.path.dirname(os.path.abspath(__file__))
        for base in (getattr(sys, "_MEIPASS", None), here):
            p = base and os.path.join(base, "fixed", "supports.json")
            if p and os.path.exists(p):
                with open(p) as f:
                    _table = json.load(f)
                break
    return _table


def recipe(lib, number):
    """What to do with this part, or None. Prints share the plain part's entry."""
    import ldraw_core as core
    n = lib.follow_moved(number.lower())
    fig = core.minifig_piece(n)
    if fig:
        n = fig[0]
    t = table()
    if n in t:
        return t[n]
    m = re.match(r"^(.+?)(p[0-9a-z]{1,6}|d[0-9a-z]{2,4})$", n)
    return t.get(lib.follow_moved(m.group(1))) if m and lib.has_part(m.group(1) + ".dat") else None


def tip45(V, axis):
    c = np.sqrt(.5)
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    W = V.copy()
    W[:, i], W[:, j] = c * V[:, i] - c * V[:, j], c * V[:, i] + c * V[:, j]
    return W


def stand(V, way):
    """Turn so `way` points up (proper rotations, so faces keep facing out)."""
    ax, s = WAYS[way]
    b, c = (ax + 1) % 3, (ax + 2) % 3
    return np.c_[V[:, b], V[:, c], V[:, ax]] if s > 0 else np.c_[V[:, c], V[:, b], -V[:, ax]]


def slice_above(V, F, z, quick=False):
    """The part above height z, closed off with a flat face (left open if quick - the checker doesn't mind)."""
    import ldraw_seal
    while np.any(np.abs(V[:, 2] - z) < 4e-4):       # don't cut exactly through corners
        z += 1.1e-3
    up = V[:, 2] > z
    k = up[F].sum(1)
    out = [F[k == 3]]
    new, pts = {}, []

    def cross(a, b):
        e = (a, b) if a < b else (b, a)
        if e not in new:
            p, q = V[e[0]], V[e[1]]
            r = p + (q - p) * (z - p[2]) / (q[2] - p[2])
            r[2] = z
            new[e] = len(V) + len(pts)
            pts.append(r)
        return new[e]
    segs, extra = [], []
    for f in F[(k == 1) | (k == 2)]:
        a, b, c = f
        for _ in range(3):                           # bring the odd corner out to the front
            if up[a] != up[b] and up[a] != up[c]:
                break
            a, b, c = b, c, a
        p, q = cross(a, b), cross(a, c)
        if up[a]:
            extra.append((a, p, q)); segs.append((p, q))
        else:
            extra += [(p, b, c), (p, c, q)]; segs.append((q, p))
    W = np.vstack([V] + ([np.array(pts)] if pts else []))
    G = np.vstack([out[0], np.array(extra, np.int64).reshape(-1, 3)])
    if quick:
        used = np.unique(G); m = np.zeros(len(W), np.int64); m[used] = np.arange(len(used))
        return W[used], m[G]
    if segs:
        occ = ldraw_seal.Occupancy(V, F)

        class Above:
            def inside(self, Q):
                r = occ.inside(np.c_[Q[:, :2], np.maximum(Q[:, 2], z + 2e-3)])
                return r & (Q[:, 2] > z)
        r = ldraw_seal.rebuild_plane(W, np.array(segs), np.array([0., 0., -1.]), -z, Above(), len(W))
        if r is not None:
            W = np.vstack([W, r[0]]); G = np.vstack([G, r[1]])
    W, G = ldraw_seal.weld(W, G)
    G = ldraw_seal.fix_tjunctions(W, G)
    if len(ldraw_seal.open_edges(G)) and not len(ldraw_seal.open_edges(F)):
        # it was sealed before the cut, so it should be after: close the last hairline seams along the cut
        for tol in (1e-3, 4e-3, 1e-2):
            W1, G1 = ldraw_seal.weld(W, G, tol)
            G1 = ldraw_seal.fix_tjunctions(W1, ldraw_seal.drop_duplicates(W1, G1), tol)
            if len(ldraw_seal.open_edges(G1)) < len(ldraw_seal.open_edges(G)):
                W, G = W1, G1
            if not len(ldraw_seal.open_edges(G)):
                break
        else:
            W1, G1, o1 = ldraw_seal.seal(W, G) if len(G) < 12000 else (W, G, 1 << 30)
            if o1 < len(ldraw_seal.open_edges(G)):
                W, G = W1, G1
    used = np.unique(G)
    m = -np.ones(len(W), np.int64); m[used] = np.arange(len(used))
    return W[used], m[G]


BOX = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])


def add_boxes(V, F, boxes, way, corner):
    """Solid blocks from the bed up into the bits that would have started in mid-air."""
    for b0, c0, b1, c1, z in boxes or ():
        x0, y0, x1, y1 = (b0, c0, b1, c1) if WAYS[way][1] > 0 else (c0, b0, c1, b1)
        x0, x1, y0, y1 = corner[0] + x0 - .03, corner[0] + x1 + .03, corner[1] + y0 - .03, corner[1] + y1 + .03
        B = np.array([[x, y, h] for h in (0, z + .12) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])
        F = np.vstack([F, BOX + len(V)]); V = np.vstack([V, B])
    return V, F


def on_bed(V):
    mn, mx = V.min(0), V.max(0)
    return V - [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]]


def place(V, F, r, quick=False):
    """[(V, F, label)] ready to print, for a part's recipe."""
    if not r:
        return [(V, F, "")]
    if r[0] == "c":
        _, way, frac, boxes = r
        out = []
        for i, w in enumerate((way, OTHER[way])):
            W = stand(V, w); W = W - W.min(0)
            H = W[:, 2].max()
            P, G = slice_above(W, F, H * (frac if i == 0 else 1 - frac), quick)
            P = P - [0, 0, P[:, 2].min()]
            P, G = add_boxes(P, G, boxes[i] if boxes else (), w, (0, 0))
            out.append((on_bed(P), G, " - half " + "AB"[i]))
        return out
    _, way, tip, shave, boxes = r
    W = stand(tip45(V, "xyz".index(tip)) if tip else V, way)
    W = W - W.min(0)
    if shave:
        W, F = slice_above(W, F, shave, quick)
        W = W - [0, 0, W[:, 2].min()]
    W, F = add_boxes(W, F, boxes, way, (0, 0))
    return [(on_bed(W), F, "")]


NOTE = {"t": "turned to print without supports", "c": "two halves - print flat, then glue", "s": "NEEDS SUPPORTS"}
