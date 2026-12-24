"""Finds how a part prints without supports: which way up, tipped 45 degrees, a sliver shaved off the bottom,
small gaps filled down to the bed, or cut in two flat halves (see ../native/bricknative.c for what counts as held up)."""
import ctypes, os
import numpy as np
LIB = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "native", "libbricknative.bin"))
P = lambda a, t: a.ctypes.data_as(ctypes.POINTER(t))
# name: (axis that points up, sign) - "up" is the part as BrickForge normally lays it, studs up
WAYS = {"up": (2, 1), "down": (2, -1), "front": (1, 1), "back": (1, -1), "left": (0, 1), "right": (0, -1)}
OK = 0.5             # mm2 of hanging plastic that's not worth worrying about
SHAVES = (0, 1, 2)   # layers of 0.2 mm


def grid(V, F, h=0.2, cap=6e7):
    T = np.ascontiguousarray(V[F], np.float32).reshape(-1, 9)
    lo = V.min(0).astype(float); size = V.max(0) - lo
    while np.prod(size / h + 1) > cap:
        h *= 1.25
    n = np.maximum(np.ceil(size / h - .05), 1).astype(np.int32)
    g = np.zeros(n, np.uint8)
    LIB.solid(P(T, ctypes.c_float), len(T), P(lo, ctypes.c_double), ctypes.c_double(h), P(n, ctypes.c_int), P(g, ctypes.c_ubyte), None)
    return g, n, h


def look(G, way, skip=0, k0=-1, mark=None):
    g, n, h = G
    ax, s = WAYS[way]
    r = np.zeros(10)
    if mark is None:
        mark = np.zeros(int(n[(ax + 1) % 3]) * int(n[(ax + 2) % 3]), np.uint8)
    q = lambda mm: int(round(mm / h))
    LIB.orient(P(g, ctypes.c_ubyte), P(n, ctypes.c_int), ax, s, int(k0), int(skip), q(1.0), q(1.8), int(5 / h / h), q(2.0), q(10),
               P(r, ctypes.c_double), P(mark, ctypes.c_ubyte))
    a = h * h
    return dict(way=way, bad=round(r[0] * a, 2), island=round(r[1] * a, 2), lump=round(r[9] * a, 2), bed=round(r[2] * a, 1), reach=round(r[3] * h, 1),
                height=round(r[4] * h, 1), foot=round(r[7] * h, 1), fill=round(r[8] * a, 2), shave=round(skip * h, 2))


def steady(r, vol):
    return r["bed"] >= min(5.0 if r["height"] > 10 else 3.0, .25 * vol ** (2 / 3)) and r["height"] <= (7 if r["foot"] >= 6 else 5) * max(r["foot"], .4)


def fine(r):
    """A few small droops (or specks inside that catch on the next layers) are fine if the part isn't altered."""
    return r["bad"] <= OK or (r["bad"] - r["island"] <= 5 and r["island"] <= 10 and r["lump"] <= 2.0 and not r["shave"] and not r.get("tip"))


def score(r):
    """Among ways that need no supports: a good wide foot, not tall, altered as little as possible."""
    return (r["bed"] ** .5 - .25 * r["height"] - (1.5 + 8 * r["shave"] if r["shave"] else 0) - (1 + .4 * r["fill"] if r["fill"] and r["way"] != "up" else 0) - .5 * r["bad"]
            - (2.5 if r.get("tip") else 0) - (4 if r["foot"] < 1.5 else 0) + (3 if r["way"] == "up" and not r.get("tip") else 0))


def tip(V, axis):
    c = np.sqrt(.5); i, j = [(1, 2), (2, 0), (0, 1)][axis]
    W = V.copy(); W[:, i] = c * V[:, i] - c * V[:, j]; W[:, j] = c * V[:, i] + c * V[:, j]
    return W


def pillars(G, way, skip=0, k0=-1):
    """Boxes to fill in under bits that start in mid-air just above the bed: [b0, c0, b1, c1, z] in mm - b, c are the
    axes after the one pointing up (x->y,z  y->z,x  z->x,y) from the part's low corner, z is height off the bed."""
    g, n, h = G
    ax = WAYS[way][0]
    m = np.zeros((int(n[(ax + 1) % 3]), int(n[(ax + 2) % 3])), np.uint8)
    look(G, way, skip, k0, m)
    boxes = []
    for k in np.unique(m[m > 0]):
        q = m == k; live = {}
        for x in range(q.shape[0] + 1):             # runs per row, merged while they repeat
            d = np.diff(np.r_[0, q[x].astype(int), 0]) if x < q.shape[0] else np.zeros(1)
            runs = set(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))
            for r in [r for r in live if r not in runs]:
                boxes.append([round(float(v), 2) for v in (live.pop(r) * h, r[0] * h, x * h, r[1] * h, (k + .5) * h)])
            for r in runs:
                live.setdefault(r, x)
    return boxes


def best(V, F, halves=True):
    """dict(fix=..., ...): 'none', 'turn', 'cut' or 'supports'."""
    G = grid(V, F)
    vol = float(G[0].sum()) * G[2] ** 3
    if vol <= 0:
        return dict(fix="empty")
    up = look(G, "up")
    if fine(up) and steady(up, vol) and not up["fill"]:
        return dict(fix="none", up=up)
    tried = [look(G, w, s) for w in WAYS for s in SHAVES]
    tame = lambda r: r["way"] == "up" and not r.get("tip") or r["fill"] <= 12    # filling a lot would show
    good = [r for r in tried if fine(r) and steady(r, vol) and tame(r)]
    if not any(r["shave"] == 0 and r["bed"] > 4 for r in good):
        for ax in range(3):
            GT = grid(tip(V, ax), F)
            tried_t = [dict(look(GT, w, s), tip="xyz"[ax]) for w in WAYS if WAYS[w][0] != ax for s in SHAVES]
            good += [r for r in tried_t if fine(r) and steady(r, vol) and tame(r)]
    if good:
        r = max(good, key=score)
        if r["fill"]:
            GF = grid(tip(V, "xyz".index(r["tip"])), F) if r.get("tip") else G
            r["boxes"] = pillars(GF, r["way"], int(round(r["shave"] / GF[2])))
        return dict(fix="turn", **r, up=up)
    if halves:
        g, n, h = G
        c = []
        for w in ("up", "front", "left"):
            ax, back = WAYS[w][0], {"up": "down", "front": "back", "left": "right"}[w]
            for f in (.5, .42, .58, .35, .65, .28, .72, .2, .8):
                k = int(round(n[ax] * f))
                if not 5 <= k <= n[ax] - 5:
                    continue
                a, b = look(G, w, k0=k), look(G, back, k0=n[ax] - k)
                if a["bad"] + b["bad"] <= max(2 * OK, .005 * (a["bed"] + b["bed"])) and steady(a, vol) and steady(b, vol):
                    c.append(dict(way=w, at=round(k * h, 2), frac=f, bed=min(a["bed"], b["bed"]), fill=a["fill"] + b["fill"]))
        if c:
            r = max(c, key=lambda r: r["bed"] ** .5 - 6 * abs(r["frac"] - .5))
            if r["fill"]:
                ax, k = WAYS[r["way"]][0], int(round(r["at"] / h))
                r["boxes"] = [pillars(G, r["way"], 0, k), pillars(G, {"up": "down", "front": "back", "left": "right"}[r["way"]], 0, n[ax] - k)]
            return dict(fix="cut", **r, up=up)
    w = min((r for r in tried if r["shave"] == 0), key=lambda r: r["bad"] - .05 * min(r["bed"], 40) - (2 if r["way"] == "up" else 0))
    return dict(fix="supports", **w, up=up)
