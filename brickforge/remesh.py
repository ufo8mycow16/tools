"""BrickForge's own repair for shapes the exact sealer can't close - what Windows' 3D repair does, for Linux.
Works out what's inside on a fine grid (native/bricknative.c), then wraps a skin round it with every point moved onto the
part's real surface, so flat faces and slopes stay exact and only sharp corners lose about a tenth of a millimetre."""
import ctypes, os
import numpy as np
_lib = None
WHY = ""


def available():
    global _lib, WHY
    if _lib is None:
        try:
            import manifold3d, skimage.measure                                  # noqa: F401
            _lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "native", "bricknative.dll" if os.name == "nt" else "libbricknative.bin"))
        except Exception as e:
            _lib, WHY = False, str(e)
    return bool(_lib)


def repair(V, F, h=0.1, cap=4.5e7):
    """(verts, faces) - one watertight skin."""
    import manifold3d as m3
    from skimage.measure import marching_cubes
    if not available():
        raise RuntimeError(WHY)
    V = np.asarray(V, float)
    T = np.ascontiguousarray(V[F], np.float32).reshape(-1, 9)
    size = V.max(0) - V.min(0)
    while np.prod(size / h + 4) > cap:
        h *= 1.12
    lo = V.min(0) - h * np.array([1.371, 1.437, 1.413])
    n = np.ceil((V.max(0) - lo) / h + 1.5).astype(np.int32)
    g = np.zeros(n, np.uint8); fr = np.zeros((3,) + tuple(n), np.uint8)
    P = lambda a, t: a.ctypes.data_as(ctypes.POINTER(t))
    _lib.solid(P(T, ctypes.c_float), len(T), P(lo, ctypes.c_double), ctypes.c_double(h), P(n, ctypes.c_int), P(g, ctypes.c_ubyte), P(fr, ctypes.c_ubyte))
    g[[0, -1]] = 0; g[:, [0, -1]] = 0; g[:, :, [0, -1]] = 0
    v, f, _, _ = marching_cubes(g.astype(np.float32), 0.5)
    ax = np.argmax(np.abs(v - np.round(v)), 1)                                   # the grid edge each point sits on
    q = np.round(v).astype(int); r = np.arange(len(v))
    low = np.floor(v[r, ax] + 1e-6).astype(int)
    q[r, ax] = low + 1
    c = fr[ax, q[:, 0], q[:, 1], q[:, 2]].astype(float)
    v[r, ax] = low + np.where(c > 0, np.clip((c - 1) / 250, .01, .99), .5)
    v = lo + (v + .5) * h
    m = m3.Manifold(m3.Mesh(v.astype(np.float32), f[:, ::-1].astype(np.uint32)))
    if m.status() != m3.Error.NoError:
        raise RuntimeError(str(m.status()))
    if m.volume() < 0:
        m = m3.Manifold(m3.Mesh(v.astype(np.float32), f.astype(np.uint32)))
    parts = m.decompose()
    keep = [p for p in parts if p.volume() > .02]                                 # drop specks
    if len(keep) < len(parts):
        m = m3.Manifold.batch_boolean(keep, m3.OpType.Add) if len(keep) > 1 else keep[0]
    m = m.simplify(.012)
    me = m.to_mesh()
    return np.asarray(me.vert_properties[:, :3], float), np.asarray(me.tri_verts, np.int64)
