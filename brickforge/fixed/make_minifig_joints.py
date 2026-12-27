"""How the fixed/minifig_*.npz pieces were made (BrickForge 2.6, Dec 2026).
LDraw draws every minifigure joint with zero clearance and most of the shapes have open seams, so printed
pieces wouldn't go together or move. These versions are watertight and have room to turn:
  hips   rebuilt from primitives: 2.4 mm hip pins with a small snap ridge, torso tabs 0.08 mm slimmer a side
  legs   hub 0.15 mm smaller than the hips' cradle, pin hole 0.15 mm bigger, inner face 0.15 mm off the hips
  torso  arm holes 0.12 mm bigger            hand   peg 0.1 mm slimmer
usage: python make_minifig_joints.py path/to/ldraw_lib.zip      (needs scipy, scikit-image, manifold3d)
Work is in mm in LDraw axes (y down); saved z up, turned the way they print best, sitting on the bed."""
import os, sys
import numpy as np
import manifold3d as m3
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ldraw_core as core
import ldraw_seal

M = m3.Manifold
AX = 4.8                 # hip axis, mm below the top of the hips
HUB, PIN = 3.5, 1.2      # radii
GAP = 0.15               # hip joint clearance


def man(V, F):
    m = M(m3.Mesh(np.asarray(V, np.float32), np.asarray(F, np.uint32)))
    assert m.status() == m3.Error.NoError, m.status()
    return m if m.volume() > 0 else man(V, np.asarray(F)[:, ::-1])


def box(x0, x1, y0, y1, z0, z1):
    return M.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def xcyl(r0, r1, x0, x1, y=AX, seg=72):
    """Cylinder / cone along x."""
    return M.cylinder(x1 - x0, r0, r1, seg).rotate([0, 90, 0]).translate([x0, y, 0])


def hips():
    tabs = M()
    s = 0.08
    for sx in (1, -1):
        a, b, d = 2.4 - s, 3.46 * .4 - s * .5, 4.48 * .4 - s * .7
        oct_ = [(b, -a), (d, -d), (a, -b), (a, b), (d, d), (b, a), (-b, a), (-d, d), (-a, b), (-a, -b), (-d, -d), (-b, -a)]
        t = m3.CrossSection([oct_]).extrude(4.4 + .5) - (M.cylinder(9, 1.6, 1.6, 48).translate([0, 0, 0.5]) ^
                                                          M.cube([2.72, 9, 9]).translate([-1.6, -4.5, 0]))
        t = t.rotate([90, 0, 0]).translate([4, .5, 0])
        # the outer side leans in to follow the torso
        lean = m3.CrossSection([[(6.4 - s, -1.6), (5.76 - s, -4.41), (9, -4.41), (9, -1.6)]]).extrude(12).translate([0, 0, -6])
        t = t - lean
        tabs += t if sx > 0 else t.mirror([1, 0, 0])
    slab = box(-7.2, 7.2, 0, 2.4, -4, 4)
    slab -= xcyl(HUB, HUB, .8, 9) + xcyl(HUB, HUB, -9, -.8)
    pin = (xcyl(PIN, PIN, 0, 3.32) + xcyl(PIN, 1.43, 3.3, 3.5) + xcyl(1.43, 1.43, 3.49, 3.7) + xcyl(1.43, 1.05, 3.69, 4.15))
    return tabs + slab + xcyl(HUB, HUB, -.8, .8) + pin + pin.mirror([1, 0, 0])


def raw(lib, n):
    t = core.Flattener(lib).flatten(n + ".dat") * core.LDU
    return core.clean_mesh(t)


def leg(lib, n, right):
    V, F, o = raw(lib, n)
    V = V + [0, AX, 0]
    if o:
        V, F, o = ldraw_seal.seal(V, F)
    m = man(V, F)
    if right:
        m = m.mirror([1, 0, 0])          # work on the +x side
    shell = xcyl(HUB + .3, HUB + .3, .5, 9) - xcyl(HUB - GAP, HUB - GAP, .4, 9.1)
    m -= shell ^ (box(0, 9, -1, AX, -9, 9) + box(0, 9, -1, 7.25, -9, 0))
    m -= xcyl(HUB + GAP, HUB + GAP, -1, .8 + GAP)
    m -= xcyl(PIN + GAP, PIN + GAP, .5, 4.2)
    m -= xcyl(1.6 + .35, PIN + GAP, .6, 1.3)          # lead-in so the pin finds the hole
    m = max(m.decompose(), key=lambda p: p.volume())
    return m.mirror([1, 0, 0]) if right else m


def solid(lib, n, H=0.08):
    """Watertight version of a library part with open seams: distance field + marching cubes."""
    V, F, _ = raw(lib, n)
    lo, hi = V.min(0) - .5, V.max(0) + .5
    off = np.array([1.3e-4, 2.9e-4, .7e-4])
    xs = [np.arange(lo[i], hi[i] + H, H) + off[i] for i in range(3)]
    shape = tuple(map(len, xs))
    occ = ldraw_seal.Occupancy(V, F)
    G = np.stack(np.meshgrid(*xs, indexing="ij"), -1).reshape(-1, 3)
    ins = np.concatenate([occ.inside(G[i:i + 200000]) for i in range(0, len(G), 200000)]).reshape(shape)
    ins = ndimage.median_filter(ins.astype(np.uint8), 3).astype(bool) if n != "x" else ins
    pts = []
    for a, b, c in V[F]:
        k = int(max(np.linalg.norm(b - a), np.linalg.norm(c - a), np.linalg.norm(c - b)) / .03) + 2
        u, v = np.meshgrid(np.linspace(0, 1, k), np.linspace(0, 1, k))
        q = u + v <= 1 + 1e-9
        pts.append(a + u[q, None] * (b - a) + v[q, None] * (c - a))
    kd = cKDTree(np.concatenate(pts))
    ed = np.where(ins, ndimage.distance_transform_edt(ins), ndimage.distance_transform_edt(~ins)) * H
    s = np.where(ins, -ed, ed)
    near = ed <= 3 * H
    d, _ = kd.query(G.reshape(shape + (3,))[near], workers=-1)
    # a surface buried inside the part isn't a boundary: only trust it next to an inside/outside change
    s[near] = np.where(ins[near], -1, 1) * np.where(ed[near] <= 1.8 * H, np.minimum(d, ed[near]), ed[near])
    v, f, _, _ = marching_cubes(s, 0.0, spacing=(H,) * 3)
    m = man(v + [x[0] for x in xs], f[:, ::-1])
    parts = m.decompose()
    m = max(parts, key=lambda p: p.volume())
    return m.simplify(0.012)


def torso(lib):
    m = solid(lib, "973")
    ax = np.array([1.97, -.34, 0]); ax /= np.linalg.norm(ax)
    ang = np.degrees(np.arctan2(ax[1], ax[0]))
    for sx in (1, -1):
        cy = (M.cylinder(2.0, 2.12, 2.12, 72).translate([0, 0, -1.0]).rotate([0, 90, 0]).rotate([0, 0, ang])
              .translate([14.543 * .4, 9.05 * .4, 0]))
        m -= cy if sx > 0 else cy.mirror([1, 0, 0])
    return m                             # v2.9: the neck is then rebuilt by ldraw_core.fit_neck (also in the saved npz)


def hand(lib):
    m = solid(lib, "3820", .06)
    c = lambda r, z0, z1: M.cylinder(z1 - z0, r, r, 72).translate([0, 0, z0])
    m -= c(1.3, .02, 6) - c(.9, -1, 7)
    m -= c(3, 4.9, 6) - M.cylinder(.5, .9, .6, 72).translate([0, 0, 4.8])
    return m


def save(name, m, rx=0.0):
    """rx: turn about x (degrees) after going to z up."""
    m = m.rotate([90 + rx, 0, 0]).simplify(0.002)
    # rotate +90 about x takes (x, y, z) to (x, -z, y): LDraw y down would end up z down, so turn it over
    me = m.to_mesh()
    V, F = np.asarray(me.vert_properties[:, :3], float), np.asarray(me.tri_verts, np.int64)
    # weld to what an STL can hold
    mn, mx = V.min(0), V.max(0)
    V = V - [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]]
    o = len(ldraw_seal.open_edges(F))
    print(f"{name:22} {len(F):6} faces  size {(mx - mn).round(2)}  open {o}  pieces {len(m.decompose())}  {m.volume():.1f} mm3")
    np.savez_compressed(os.path.join(HERE, name + ".npz"), v=V.astype(np.float32), f=F.astype(np.int32))


LEGS = {"minifig_leg_left": ("20460b", False), "minifig_leg_right": ("20461b", True),
        "minifig_leg_medium_left": ("37366", False), "minifig_leg_medium_right": ("37365", True),
        "minifig_leg_long_left": ("87775", False), "minifig_leg_long_right": ("87776", True),
        "minifig_leg_long_open_left": ("99100", False), "minifig_leg_long_open_right": ("99101", True)}


def build(lib):
    out = {"minifig_hips": hips(), "minifig_torso": torso(lib), "minifig_hand": hand(lib)}
    out["minifig_arm_right"] = solid(lib, "3818")
    out["minifig_arm_left"] = out["minifig_arm_right"].mirror([1, 0, 0])
    for k, (n, r) in LEGS.items():
        out[k] = leg(lib, n, r)
    return out


# z up is LDraw -y: turning -90 about x. Hips print upside down (torso tabs on the bed), arms with the
# wrist opening on the bed, hands with the grip ring flat.
TURN = {"minifig_hips": 0.0}

if __name__ == "__main__":
    lib = core.Library(sys.argv[1])
    for k, m in build(lib).items():
        rx = {"minifig_hips": 0.0, "minifig_arm_right": 180 + 45, "minifig_arm_left": 180 + 45, "minifig_hand": 180 + 15}.get(k, 180.0)
        save(k, m, rx)
