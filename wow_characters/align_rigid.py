"""Rotation + move taking glb B's meshes onto the same meshes inside glb A (A = B @ R.T + t), e.g. a building built
on its own (wmo) found inside an area build.   python3 align_rigid.py A.glb B.glb"""
import sys, collections, numpy as np
from align_glb import prims
A = prims(sys.argv[1]); B = prims(sys.argv[2])
def key(P):
    n = min(len(P), 25)
    return (len(P), tuple(np.round(np.linalg.norm(P[1:n] - P[0], axis=1), 2)))
idx = {}
for P in A:
    if len(P) >= 80: idx.setdefault(key(P), []).append(P)
res = []
for Q in B:
    if len(Q) < 80: continue
    for P in idx.get(key(Q), []):
        cq, cp = Q.mean(0), P.mean(0)
        U, S, Vt = np.linalg.svd((Q - cq).T @ (P - cp)); D = np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))])
        R = Vt.T @ D @ U.T; t = cp - cq @ R.T
        if np.abs(Q @ R.T + t - P).max() < 0.05: res.append((R, t))
print(len(res), 'matching meshes')
if res:
    c = collections.Counter((tuple(np.round(R.ravel(), 3)), tuple(np.round(t, 1))) for R, t in res)
    (R, t), n = c.most_common(1)[0]
    R = np.array(R).reshape(3, 3)
    print('R', np.round(R, 4).tolist()); print('t', list(t)); print('yaw_deg', round(float(np.degrees(np.arctan2(R[0, 2], R[0, 0]))), 2))
