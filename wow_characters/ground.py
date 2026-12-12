"""Heights in a set glb.
python3 ground.py set.glb wx wy [max=Y] ...   (WoW world x y -> glb-local x, z and the surface heights there)"""
import sys, json, struct, numpy as np


def load(p):
    d = open(p, 'rb').read()
    jl = struct.unpack_from('<I', d, 12)[0]
    J = json.loads(d[20:20 + jl])
    B = d[20 + jl + 8:]

    def acc(i, n):
        a = J['accessors'][i]; v = J['bufferViews'][a['bufferView']]
        o = v.get('byteOffset', 0) + a.get('byteOffset', 0)
        dt = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}[a['componentType']]
        x = np.frombuffer(B, dt, a['count'] * n, o)
        return x.reshape(-1, n) if n > 1 else x

    T = []
    for m in J['meshes']:
        for pr in m['primitives']:
            P = acc(pr['attributes']['POSITION'], 3)
            I = acc(pr['indices'], 1).reshape(-1, 3)
            T.append(P[I])
    return np.concatenate(T), J.get('asset', {}).get('extras', {}).get('origin', [0, 0, 0])


def heights(T, x, z, maxy=1e9):
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    mnx = np.minimum(np.minimum(a[:, 0], b[:, 0]), c[:, 0]); mxx = np.maximum(np.maximum(a[:, 0], b[:, 0]), c[:, 0])
    mnz = np.minimum(np.minimum(a[:, 2], b[:, 2]), c[:, 2]); mxz = np.maximum(np.maximum(a[:, 2], b[:, 2]), c[:, 2])
    sel = (mnx <= x) & (mxx >= x) & (mnz <= z) & (mxz >= z)
    hs = []
    for A, Bv, C in zip(a[sel], b[sel], c[sel]):
        v0 = Bv - A; v1 = C - A
        den = v0[0] * v1[2] - v1[0] * v0[2]
        if abs(den) < 1e-9:
            continue
        px, pz = x - A[0], z - A[2]
        u = (px * v1[2] - v1[0] * pz) / den
        w = (v0[0] * pz - px * v0[2]) / den
        if u >= 0 and w >= 0 and u + w <= 1:
            hs.append(float(A[1] + u * v0[1] + w * v1[1]))
    return sorted(h for h in hs if h <= maxy)


if __name__ == '__main__':
    T, org = load(sys.argv[1])
    a = sys.argv[2:]
    while a:
        wx, wy = float(a[0]), float(a[1]); a = a[2:]
        maxy = 1e9
        if a and a[0].startswith('max='):
            maxy = float(a[0][4:]); a = a[1:]
        g = np.array([-wy, 0.0, -wx]) - np.array(org, float)
        hs = heights(T, g[0], g[2], maxy)
        print(f'{wx} {wy} -> x {g[0]:.1f} z {g[2]:.1f} heights {[round(h, 2) for h in hs[-6:]]}')
