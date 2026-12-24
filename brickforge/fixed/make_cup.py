"""How fixed/minifig_cup.npz was made (BrickForge 2.7, Dec 2026) - the 3899 cup, so it prints without supports.
Upright, the handle's loose end started 2.4 mm off the bed. Upside down the rim sits on the bed, but the handle's
top is a round 3.2 mm bar that would only touch along a line (Glen spotted it), so it gets a flat strip 2 mm wide
with steep sides. The upright post - the bit a minifig hand holds - stays a round 3.2 mm bar.
Rebuilt from primitives at LDraw's sizes; inside, wall and floor meet at 45 degrees so the floor is a short bridge.
Drawn here the way it prints: rim at z = 0. usage: python make_cup.py"""
import os
import numpy as np
from make_minifig_joints import M, HERE, ldraw_seal


def cyl(r, z0, z1, r2=None, y=0.0):
    return M.cylinder(z1 - z0, r, r if r2 is None else r2, 96).translate([0, y, z0])


def cup():
    post_y, r = -8.0, 1.6                                    # handle bar, 3.2 mm
    outer = cyl(3.8, 0, 7.2) + cyl(4.0, 0, 1.6) + cyl(3.2, 7.1, 9.6)
    post = cyl(r, r, 7.2, y=post_y)
    bar = M.cylinder(-post_y - 3.6, r, r, 96).rotate([90, 0, 0]).translate([0, -3.6, r])
    foot = M.cube([2.0, 5.4, .02]).translate([-1.0, -9.0, 0])
    handle = post + M.batch_hull([bar, cyl(r, r, r + .02, y=post_y), foot])
    bowl = cyl(3.2, -1, 5.2) + cyl(3.2, 5.19, 6.4, 2.0)
    return outer + handle - bowl - cyl(2.4, 7.2, 10)


if __name__ == "__main__":
    m = cup()
    me = m.to_mesh()
    V, F = np.asarray(me.vert_properties[:, :3], float), np.asarray(me.tri_verts, np.int64)
    mn, mx = V.min(0), V.max(0)
    V = V - [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]]
    print("size", (mx - mn).round(2), "faces", len(F), "open", len(ldraw_seal.open_edges(F)), "pieces", len(m.decompose()), "mm3", round(m.volume(), 1))
    np.savez_compressed(os.path.join(HERE, "minifig_cup.npz"), v=V.astype(np.float32), f=F.astype(np.int32))
