import sys, numpy as np, trimesh
from PIL import Image

COL = {"body": (0.45, 0.66, 0.80), "black": (0.12, 0.12, 0.13), "silver": (0.78, 0.79, 0.80),
       "white": (0.93, 0.93, 0.90), "copper": (0.78, 0.45, 0.25), "clear": (0.85, 0.92, 0.95),
       "red": (0.85, 0.12, 0.10), "orange": (0.95, 0.50, 0.10), "yellow": (0.98, 0.85, 0.15), "grey": (0.75, 0.75, 0.74)}
COL["body"] = (0.55, 0.70, 0.85)
COL["magenta"] = (0.85, 0.2, 0.85)


def render(folder, out, az, el, W=1800, H=1000, names=None):
    tris, cols, alpha = [], [], []
    for nm, c in COL.items():
        if names and nm not in names:
            continue
        try:
            m = trimesh.load(f"{folder}/{nm}.stl")
        except Exception:
            continue
        tris.append(m.triangles); cols.append(np.tile(c, (len(m.faces), 1)))
        alpha.append(np.full(len(m.faces), 0.25 if nm == "clear" else 1.0))
    T = np.concatenate(tris); C = np.concatenate(cols); A = np.concatenate(alpha)
    a, e = np.radians(az), np.radians(el)
    # camera: rotate world so view dir is -z
    Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
    # world: x along rifle, y side, z up. view coords: u right, v up, w toward viewer
    M = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])  # (x,y,z)->(x, z, -y): looking from -y (left side)
    R = Rx @ M @ Rz
    P = T.reshape(-1, 3) @ R.T
    P = P.reshape(-1, 3, 3)
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    nl = np.linalg.norm(n, axis=1) + 1e-9
    n = n / nl[:, None]
    light = np.array([-0.3, 0.5, 0.8]); light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.abs(n @ light)
    lo = P.reshape(-1, 3).min(0); hi = P.reshape(-1, 3).max(0)
    s = min((W - 80) / (hi[0] - lo[0]), (H - 80) / (hi[1] - lo[1]))
    X = (P[..., 0] - lo[0]) * s + 40
    Y = H - ((P[..., 1] - lo[1]) * s + 40)
    Z = P[..., 2]
    img = np.ones((H, W, 3)) * np.array([0.16, 0.17, 0.19])
    zb = np.full((H, W), -1e18)
    opaque = A >= 1
    order = np.arange(len(T))

    def raster(idx, blend):
        for t in idx:
            xs, ys, zs = X[t], Y[t], Z[t]
            x0, x1 = int(max(0, np.floor(xs.min()))), int(min(W - 1, np.ceil(xs.max())))
            y0, y1 = int(max(0, np.floor(ys.min()))), int(min(H - 1, np.ceil(ys.max())))
            if x1 < x0 or y1 < y0:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if abs(d) < 1e-12:
                continue
            l0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
            l1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
            l2 = 1 - l0 - l1
            ins = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
            if not ins.any():
                continue
            z = l0 * zs[0] + l1 * zs[1] + l2 * zs[2]
            sub = zb[y0:y1 + 1, x0:x1 + 1]
            vis = ins & (z > sub)
            c = np.array(C[t]) * shade[t]
            if blend:
                img[y0:y1 + 1, x0:x1 + 1][vis] = img[y0:y1 + 1, x0:x1 + 1][vis] * 0.7 + c * 0.3
            else:
                sub[vis] = z[vis]
                img[y0:y1 + 1, x0:x1 + 1][vis] = c

    raster(order[opaque], False)
    tr = order[~opaque]
    raster(tr[np.argsort(Z[tr].mean(1))], True)
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(out)


if __name__ == "__main__":
    folder, out, az, el = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    render(folder, out, az, el)
