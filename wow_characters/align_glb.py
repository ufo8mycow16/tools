"""Offset that puts glb B onto glb A (the same WoW place built with different origins): matches identical meshes.
    python3 align_glb.py A.glb B.glb   -> most common (dx, dy, dz) with A = B + offset
Raw vertex positions (node transforms ignored)."""
import sys, json, struct, numpy as np
from collections import Counter


def prims(path):
    b = open(path, 'rb').read(); jl = struct.unpack_from('<I', b, 12)[0]; j = json.loads(b[20:20+jl]); bo = 20 + jl + 8
    out = []
    for m in j['meshes']:
        for p in m['primitives']:
            a = j['accessors'][p['attributes']['POSITION']]; bv = j['bufferViews'][a['bufferView']]
            P = np.frombuffer(b, '<f4', a['count']*3, bo + bv['byteOffset'] + a.get('byteOffset', 0)).reshape(-1, 3)
            out.append(P)
    return out


if __name__ == "__main__":
    A = prims(sys.argv[1]); B = prims(sys.argv[2])
    def key(P):
        d = P - P[0]
        return (len(P), tuple(np.round(d[:: max(1, len(P)//20)].ravel(), 2)))
    idx = {}
    for P in B:
        if len(P) >= 60: idx.setdefault(key(P), []).append(P)
    offs = Counter()
    for P in A:
        if len(P) < 60: continue
        for Q in idx.get(key(P), []):
            offs[tuple(np.round(P[0] - Q[0], 2))] += 1
    print(offs.most_common(5))
