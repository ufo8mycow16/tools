#!/usr/bin/env python3
"""Virtual 3D printer.

Slices a part with the H2D's real Bambu settings, then 'prints' the G-code bead by bead,
layer by layer, and compares the plastic that would come out against the original design:

  * missing  - places the design has material but no plastic gets laid (too thin, dropped features)
  * excess   - plastic outside the design (bloated features, affects fits)
  * overhang - plastic laid over thin air (droop / sag / failed print risk)
  * floating - islands that start in mid-air (print failure unless supported)

It can't do real physics (stringing, warping, silk being silk), but it shows exactly what the
printer is told to do and flags where that differs from the design.

usage:  vprint.py part.stl [--rotate rx,ry,rz] [--flip] [--supports] [--process NAME] [--out DIR]
"""
import argparse, json, math, os, re, subprocess, sys, time
import numpy as np
import trimesh
import cv2
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bambu2prusa as b2p

BED_C = (175.0, 160.0)
SUPPORT_TYPES = ("Support material", "Support material interface")


# ------------------------------------------------------------------ preparing + slicing
def prepare(stl, rotate=(0, 0, 0), out_stl="oriented.stl"):
    m = trimesh.load(stl, force="mesh")
    rx, ry, rz = [math.radians(a) for a in rotate]
    for ang, ax in ((rx, [1, 0, 0]), (ry, [0, 1, 0]), (rz, [0, 0, 1])):
        if ang:
            m.apply_transform(trimesh.transformations.rotation_matrix(ang, ax))
    lo, hi = m.bounds
    m.apply_translation([BED_C[0] - (lo[0] + hi[0]) / 2, BED_C[1] - (lo[1] + hi[1]) / 2, -lo[2]])
    m.export(out_stl)
    return m


def slice_part(stl, ini, gcode):
    cmd = ["prusa-slicer", "--export-gcode", "--load", ini, "--dont-arrange", "--center",
           f"{BED_C[0]},{BED_C[1]}", "-o", gcode, stl]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600,
                       env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
    if r.returncode != 0 or not os.path.exists(gcode):
        raise RuntimeError("slicer failed:\n" + r.stdout[-2000:] + r.stderr[-2000:])
    return r.stdout + r.stderr


# ------------------------------------------------------------------ reading the G-code
def read_gcode(path):
    layers = []          # [z, height, [ (x0,y0,x1,y1,w,type) ... ]]
    x = y = 0.0
    z = 0.0
    h = 0.2
    w = 0.45
    typ = ""
    cur = None
    info = {}
    num = re.compile(r"([XYZEF])(-?\d*\.?\d+)")
    with open(path) as fh:
        for line in fh:
            if line.startswith(";"):
                if line.startswith(";Z:"):
                    z = float(line[3:])
                    cur = [z, h, []]
                    layers.append(cur)
                elif line.startswith(";HEIGHT:"):
                    h = float(line[8:])
                    if cur is not None:
                        cur[1] = h
                elif line.startswith(";WIDTH:"):
                    w = float(line[7:])
                elif line.startswith(";TYPE:"):
                    typ = line[6:].strip()
                elif "estimated printing time (normal mode)" in line:
                    info["time"] = line.split("=", 1)[1].strip()
                elif "filament used [g]" in line:
                    info["grams"] = float(line.split("=", 1)[1])
                elif "filament used [mm]" in line:
                    info["mm"] = float(line.split("=", 1)[1])
                continue
            if not (line.startswith("G1") or line.startswith("G0")):
                continue
            code = line.split(";", 1)[0]
            vals = dict(num.findall(code))
            nx = float(vals["X"]) if "X" in vals else x
            ny = float(vals["Y"]) if "Y" in vals else y
            e = float(vals.get("E", 0))
            if e > 0 and (nx != x or ny != y) and cur is not None:
                cur[2].append((x, y, nx, ny, w, typ))
            x, y = nx, ny
    layers = [L for L in layers if L[2]]
    return layers, info


# ------------------------------------------------------------------ rasterising
class Grid:
    def __init__(self, lo, hi, res):
        self.res = res
        self.x0, self.y0 = lo[0] - 3, lo[1] - 3
        self.nx = int(math.ceil((hi[0] - lo[0] + 6) / res))
        self.ny = int(math.ceil((hi[1] - lo[1] + 6) / res))

    def px(self, x, y):
        return (x - self.x0) / self.res, (y - self.y0) / self.res

    def blank(self):
        return np.zeros((self.ny, self.nx), np.uint8)


def draw_beads(grid, segs, want):
    img = grid.blank()
    SH = 4                     # sub-pixel bits for cv2
    k = 1 << SH
    for sg in segs:
        x0, y0, x1, y1, w, t = sg[:6]
        if not want(t):
            continue
        a = grid.px(x0, y0)
        b = grid.px(x1, y1)
        th = max(1, int(round(w / grid.res)))
        cv2.line(img, (int(a[0] * k), int(a[1] * k)), (int(b[0] * k), int(b[1] * k)), 1, th,
                 lineType=cv2.LINE_8, shift=SH)
    return img.astype(bool)


def draw_section(grid, mesh, z):
    img = grid.blank()
    try:
        sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    except Exception:
        sec = None
    if sec is None:
        return img.astype(bool)
    p2, T = sec.to_2D()
    # to_2D shifts coordinates: map back to world XY
    for poly in p2.polygons_full:
        def ring(coords):
            pts = np.c_[coords, np.zeros(len(coords)), np.ones(len(coords))] @ T.T
            pp = np.array([grid.px(px_, py_) for px_, py_ in pts[:, :2]]) * 16
            return pp.astype(np.int32)
        cv2.fillPoly(img, [ring(np.array(poly.exterior.coords))], 1, lineType=cv2.LINE_8, shift=4)
        for hole in poly.interiors:
            cv2.fillPoly(img, [ring(np.array(hole.coords))], 0, lineType=cv2.LINE_8, shift=4)
    return img.astype(bool)


def disk(rpx):
    rpx = max(1, int(round(rpx)))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rpx + 1, 2 * rpx + 1))


def morph(mask, kernel, op):
    m = mask.astype(np.uint8)
    return (cv2.dilate(m, kernel) if op == "dilate" else cv2.erode(m, kernel)).astype(bool)


# ------------------------------------------------------------------ the virtual print
def virtual_print(mesh, layers, cfg, coarse_target=260):
    lo, hi = mesh.bounds
    span = max(hi[0] - lo[0], hi[1] - lo[1])
    res = float(np.clip(span / 1200.0, 0.04, 0.15))
    grid = Grid(lo, hi, res)
    perims = int(cfg["perimeters"])
    # the band the walls should fill: outer wall + inner walls (beads overlap a little)
    shell_w = float(cfg["external_perimeter_extrusion_width"]) + (perims - 1) * float(cfg["perimeter_extrusion_width"]) * 0.9 - 0.05
    k_shell = disk(shell_w / res)
    k_tol = disk(1)
    # coarse grid for the 3D picture + 3D grouping of problems
    cres = max(res, span / coarse_target)
    f = max(1, int(round(cres / res)))
    cny, cnx = grid.ny // f, grid.nx // f

    stack = {k: [] for k in ("printed", "missing", "overhang", "support", "floating", "solid")}
    zs = []
    per_layer = []
    prev = None
    prev_sup = None
    prev_design = None
    t0 = time.time()
    for li, (z, h, segs) in enumerate(layers):
        printed = draw_beads(grid, segs, lambda t: t not in SUPPORT_TYPES)
        support = draw_beads(grid, segs, lambda t: t in SUPPORT_TYPES)
        design = draw_section(grid, mesh, z - h / 2)
        shell = design & ~morph(design, k_shell, "erode")
        tol = k_tol if li else disk(1 + float(cfg.get("elefant_foot_compensation", 0)) / res)  # first layer is pulled in on purpose
        missing = morph(shell, tol, "erode") & ~morph(printed, k_tol, "dilate")
        if prev is None:
            over = np.zeros_like(printed)
            floating_px = 0
            dist = None
            bridge_px = None
            floating_mask = np.zeros_like(printed)
        else:
            reach = max(1, int(round(max(h, 0.2) / res)))   # ~45 degrees a layer
            # a layer sits on whatever plastic is under it - inside the part that includes the
            # sparse infill zone (solid layers over infill are normal), so use the design below too
            below = morph(prev | prev_sup | prev_design, disk(reach), "dilate")
            over = printed & ~below
            bridge_px = draw_beads(grid, segs, lambda t: t == "Bridge infill")
            dist = ndimage.distance_transform_edt(~below) * res if over.any() else None
            # islands with nothing underneath at all
            floating_mask = np.zeros_like(printed)
            lab, n = ndimage.label(printed)
            floating_px = 0
            if n:
                touch = ndimage.maximum(below.astype(np.uint8), lab, index=np.arange(1, n + 1))
                areas = ndimage.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1))
                bad = [i + 1 for i, (a, t) in enumerate(zip(areas, touch)) if t == 0 and a * res * res > 0.3]
                floating_px = int(sum(areas[i - 1] for i in bad))
                if bad:
                    floating_mask = np.isin(lab, bad)
        per_layer.append({
            "z": round(z, 3), "h": h,
            "design_mm2": float(design.sum() * res * res),
            "printed_mm2": float(printed.sum() * res * res),
            "missing_mm2": float(missing.sum() * res * res),
            "overhang_mm2": float(over.sum() * res * res),
            "floating_mm2": float(floating_px * res * res),
            # how far the unsupported plastic reaches from anything holding it up
            "cantilever_mm": float(dist[over & ~bridge_px].max()) if dist is not None and (over & ~bridge_px).any() else 0.0,
            "bridge_reach_mm": float(dist[over & bridge_px].max()) if dist is not None and (over & bridge_px).any() else 0.0,
        })
        # for the 3D picture: plastic plus the design's inside (so sparse infill doesn't turn into a sponge)
        solid = printed | morph(design, k_shell, "erode")
        for key, msk in (("printed", printed), ("missing", missing), ("overhang", over), ("support", support),
                         ("floating", floating_mask), ("solid", solid)):
            c = msk[:cny * f, :cnx * f].reshape(cny, f, cnx, f).max(axis=(1, 3))
            stack[key].append(np.packbits(c, axis=None))
        zs.append(z)
        per_layer[-1]["_full"] = None
        prev, prev_sup, prev_design = printed, support, design
        if li % 50 == 0:
            print(f"  layer {li + 1}/{len(layers)}  z={z:.2f}  ({time.time() - t0:.0f}s)", flush=True)
    vols = {}
    for key, lst in stack.items():
        vols[key] = np.stack([np.unpackbits(a)[:cny * cnx].reshape(cny, cnx) for a in lst]).astype(bool)
    geo = {"x0": grid.x0, "y0": grid.y0, "res": res, "cres": res * f, "zs": zs}
    return per_layer, vols, geo


# ------------------------------------------------------------------ finding problems
def find_problems(vols, geo, per_layer, cfg):
    probs = []
    cres = geo["cres"]
    zs = np.array(geo["zs"])
    lh = float(cfg["layer_height"])

    def where(sl):
        zsl, ysl, xsl = sl
        return {
            "x_mm": [round(geo["x0"] + xsl.start * cres, 1), round(geo["x0"] + xsl.stop * cres, 1)],
            "y_mm": [round(geo["y0"] + ysl.start * cres, 1), round(geo["y0"] + ysl.stop * cres, 1)],
            "z_mm": [round(float(zs[zsl.start]) - lh, 2), round(float(zs[zsl.stop - 1]), 2)],
        }

    # missing features: group in 3D, ignore single-voxel speckle
    lab, n = ndimage.label(vols["missing"])
    keep = np.zeros(n + 1, bool)
    if n:
        sizes = ndimage.sum(vols["missing"], lab, index=np.arange(1, n + 1))
        for i, sl in enumerate(ndimage.find_objects(lab)):
            vol_mm3 = sizes[i] * cres * cres * lh
            ex = (sl[2].stop - sl[2].start) * cres
            ey = (sl[1].stop - sl[1].start) * cres
            if vol_mm3 < 1.0 or (ex < 0.7 and ey < 0.7):    # sharp-corner rounding, not a real loss
                continue
            keep[i + 1] = True
            probs.append({"kind": "missing", "volume_mm3": round(float(vol_mm3), 2), **where(sl),
                          "severity": "high" if vol_mm3 > 5 else "medium",
                          "what": "the design has material here but the printer lays no plastic "
                                  "(feature thinner than the walls the slicer can make)"})
    vols["missing_shown"] = keep[lab]
    # overhangs: group in 3D, measure the widest unsupported strip
    lab, n = ndimage.label(vols["overhang"])
    keep_o = np.zeros(n + 1, bool)
    if n:
        sizes = ndimage.sum(vols["overhang"], lab, index=np.arange(1, n + 1))
        for i, sl in enumerate(ndimage.find_objects(lab)):
            area = sizes[i] * cres * cres
            if area < 2.0:
                continue
            rng = per_layer[sl[0].start:sl[0].stop]
            cant = max(pl["cantilever_mm"] for pl in rng)
            brg = max(pl["bridge_reach_mm"] for pl in rng)
            # cantilevers droop quickly; bridges (anchored both ends) are fine much further
            s_c = 2 if cant > 5 else (1 if cant > 1.5 else 0)
            s_b = 2 if brg > 15 else (1 if brg > 8 else 0)
            sev = ["low", "medium", "high"][max(s_c, s_b)]
            keep_o[i + 1] = sev != "low"
            if s_c >= s_b:
                what = f"overhang sticks out {cant:.1f} mm with nothing under it - expect droop/curl" if sev != "low" \
                    else "small overhang - should be fine"
            else:
                what = f"bridge reaches {brg:.1f} mm from its supports - expect some sag" if sev != "low" \
                    else "short bridge - should be fine"
            probs.append({"kind": "overhang", "area_mm2": round(float(area), 1), "cantilever_mm": round(cant, 1),
                          "bridge_reach_mm": round(brg, 1), **where(sl), "severity": sev, "what": what})
    vols["overhang_shown"] = keep_o[lab]
    fl = [pl for pl in per_layer if pl["floating_mm2"] > 0]
    if fl:
        probs.append({"kind": "floating", "severity": "high", "layers": len(fl),
                      "z_mm": [fl[0]["z"], fl[-1]["z"]],
                      "what": "islands that start in mid-air - will fail without supports"})
    order = {"high": 0, "medium": 1, "low": 2}
    probs.sort(key=lambda p: (order[p["severity"]], -p.get("volume_mm3", p.get("area_mm2", 0))))
    return probs


# ------------------------------------------------------------------ pictures
def vol_to_stl(vol, geo, path):
    from skimage import measure
    if vol.sum() == 0:
        return False
    v = np.pad(vol.astype(np.float32), 1)
    zs = np.array(geo["zs"])
    dz = float(np.median(np.diff(zs))) if len(zs) > 1 else 0.2
    verts, faces, _, _ = measure.marching_cubes(v, 0.5, spacing=(dz, geo["cres"], geo["cres"]))
    # (z, y, x) -> (x, y, z)
    verts = verts[:, [2, 1, 0]]
    verts[:, 0] += geo["x0"] - geo["cres"]
    verts[:, 1] += geo["y0"] - geo["cres"]
    verts[:, 2] += zs[0] - dz - dz
    trimesh.Trimesh(verts, faces).export(path)
    return True


def layer_closeup(mesh, layers, cfg, li, box, path, scale=14):
    """Draw one layer: design outline (white), beads (coloured by type) - for a problem spot."""
    z, h, segs = layers[li]
    (xa, xb), (ya, yb) = box
    W, H = int((xb - xa) * scale) + 1, int((yb - ya) * scale) + 1
    img = np.full((H, W, 3), 30, np.uint8)
    cols = {"External perimeter": (60, 170, 255), "Perimeter": (40, 130, 220), "Overhang perimeter": (60, 60, 255),
            "Bridge infill": (200, 80, 255), "Gap fill": (255, 220, 80), "Top solid infill": (80, 200, 80),
            "Solid infill": (90, 160, 120), "Internal infill": (160, 110, 90)}   # BGR
    for sg in segs:
        x0, y0, x1, y1, w, t = sg[:6]
        c = cols.get(t, (160, 160, 160))
        a = (int((x0 - xa) * scale * 16), int((yb - y0) * scale * 16))
        b = (int((x1 - xa) * scale * 16), int((yb - y1) * scale * 16))
        cv2.line(img, a, b, c, max(1, int(w * scale)), cv2.LINE_AA, 4)
    try:
        sec = mesh.section(plane_origin=[0, 0, z - h / 2], plane_normal=[0, 0, 1])
        for ent in sec.discrete:
            pts = np.array([((p[0] - xa) * scale, (yb - p[1]) * scale) for p in ent], np.int32)
            cv2.polylines(img, [pts], False, (255, 255, 255), 1, cv2.LINE_AA)
    except Exception:
        pass
    cv2.putText(img, f"layer {li + 1}  z={z:.2f}", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
    cv2.imwrite(path, img)


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--rotate", default="0,0,0", help="degrees about x,y,z before placing on the bed")
    ap.add_argument("--supports", action="store_true", help="turn supports on (Bambu tree(auto))")
    ap.add_argument("--buildplate-only", action="store_true")
    ap.add_argument("--process", default=b2p.DEFAULT_PROCESS)
    ap.add_argument("--filament", default=b2p.DEFAULT_FILAMENT)
    ap.add_argument("--machine", default=b2p.DEFAULT_MACHINE)
    ap.add_argument("--set", action="append", default=[], help="extra slicer override key=value")
    ap.add_argument("--out", default=None)
    ap.add_argument("--bambu", default=None, help="slice with the REAL Bambu Studio engine using this project_settings.config")
    a = ap.parse_args()
    if a.bambu:
        return main_bambu(a)
    name = os.path.splitext(os.path.basename(a.stl))[0]
    out = a.out or os.path.join("vprint_out", name)
    os.makedirs(out, exist_ok=True)
    over = dict(kv.split("=", 1) for kv in a.set)
    if a.buildplate_only:
        over["support_material_buildplate_only"] = 1
    cfg, prof = b2p.build(a.machine, a.process, a.filament, supports=a.supports or None, overrides=over)
    ini = os.path.join(out, "slicer.ini")
    b2p.write_ini(cfg, ini)
    rot = [float(v) for v in a.rotate.split(",")]
    mesh = prepare(a.stl, rot, os.path.join(out, "on_bed.stl"))
    print(f"[{name}] slicing with {prof['machine']} / {prof['process']} / {prof['filament']}")
    gpath = os.path.join(out, name + ".gcode")
    slice_part(os.path.join(out, "on_bed.stl"), ini, gpath)
    layers, info = read_gcode(gpath)
    # line the G-code up with the mesh (the slicer may nudge the position)
    pts = np.array([(s[0], s[1]) for L in layers for s in L[2] if s[5] not in SUPPORT_TYPES] +
                   [(s[2], s[3]) for L in layers for s in L[2] if s[5] not in SUPPORT_TYPES])
    lo, hi = mesh.bounds
    off = ((lo[0] + hi[0]) / 2 - (pts[:, 0].min() + pts[:, 0].max()) / 2,
           (lo[1] + hi[1]) / 2 - (pts[:, 1].min() + pts[:, 1].max()) / 2)
    if abs(off[0]) > 0.05 or abs(off[1]) > 0.05:
        layers = [[z, h, [(x0 + off[0], y0 + off[1], x1 + off[0], y1 + off[1], w, t) for (x0, y0, x1, y1, w, t) in segs]]
                  for z, h, segs in layers]
    rep = analyze(mesh, layers, cfg, out, name, info, extra={"profiles": prof, "rotate": rot,
                                                            "supports": bool(cfg["support_material"])})
    print(summary(rep))
    return rep


BBS_SLICE = os.environ.get("BBS_SLICE", "/home/claude/bbs/BambuStudio-02.09.02.62/build/src/bbs_slice")


def main_bambu(a):
    """same check, but sliced by Bambu Studio's own engine (bbs_slice) with Glen's real settings"""
    import bambu_gcode, vprint_plate
    name = os.path.splitext(os.path.basename(a.stl))[0]
    out = os.path.abspath(a.out or os.path.join("vprint_out", name))
    os.makedirs(out, exist_ok=True)
    sett = json.load(open(a.bambu))
    over = dict(kv.split("=", 1) for kv in a.set)
    if a.supports:
        over["enable_support"] = "1"
    if a.buildplate_only:
        over["support_on_build_plate_only"] = "1"
    sett.update(over)
    spath = os.path.join(out, "bambu_settings.json")
    json.dump(sett, open(spath, "w"), indent=1)
    rot = [float(v) for v in a.rotate.split(",")]
    mesh = prepare(a.stl, rot, os.path.join(out, "on_bed.stl"))
    gpath = os.path.join(out, name + ".gcode")
    print(f"[{name}] slicing with the real Bambu Studio engine ({sett.get('printer_settings_id')} / "
          f"{sett.get('print_settings_id')} / {(sett.get('filament_settings_id') or [''])[0]})")
    r = subprocess.run([BBS_SLICE, os.path.join(out, "on_bed.stl"), spath, gpath], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(gpath):
        raise RuntimeError("bbs_slice failed:\n" + r.stderr[-2000:])
    text = open(gpath).read()
    layers7, info = bambu_gcode.parse(text, default_obj=name)
    layers = [[z, h, [sg[:6] for sg in segs]] for z, h, segs in layers7]
    cfg = vprint_plate.cfg_from_bambu(sett)
    for k in ("time", "grams"):
        pass
    m = re.search(r"total estimated time: ([^\n;]+)", text)
    g = re.search(r"total filament weight \[g\] : ([0-9.]+)", text)
    if m: info["time"] = m.group(1).strip()
    if g: info["grams"] = float(g.group(1))
    pts = np.array([(s[0], s[1]) for L in layers for s in L[2] if s[5] not in SUPPORT_TYPES] +
                   [(s[2], s[3]) for L in layers for s in L[2] if s[5] not in SUPPORT_TYPES])
    lo, hi = mesh.bounds
    off = ((lo[0] + hi[0]) / 2 - (pts[:, 0].min() + pts[:, 0].max()) / 2,
           (lo[1] + hi[1]) / 2 - (pts[:, 1].min() + pts[:, 1].max()) / 2)
    layers = [[z, h, [(x0 + off[0], y0 + off[1], x1 + off[0], y1 + off[1], w, t) for (x0, y0, x1, y1, w, t) in segs]]
              for z, h, segs in layers]
    rep = analyze(mesh, layers, cfg, out, name, info, extra={"slicer": "Bambu Studio 02.09.02.62 engine", "rotate": rot,
                                                            "supports": bool(cfg["support_material"])})
    print(summary(rep))
    return rep


def analyze(mesh, layers, cfg, out, name, info, extra=None):
    os.makedirs(out, exist_ok=True)
    print(f"[{name}] {len(layers)} layers, virtually printing...")
    per_layer, vols, geo = virtual_print(mesh, layers, cfg)
    probs = find_problems(vols, geo, per_layer, cfg)
    # pictures
    pv = os.path.join(out, "_preview")
    os.makedirs(pv, exist_ok=True)
    flo = vols["floating"]
    for k in range(1, flo.shape[0]):          # a floating island stays bad all the way up
        flo[k] |= flo[k - 1] & vols["printed"][k]
    vol_to_stl(vols["solid"] & ~vols["overhang_shown"] & ~flo, geo, os.path.join(pv, "body.stl"))
    vol_to_stl(vols["missing_shown"], geo, os.path.join(pv, "red.stl"))
    vol_to_stl(vols["overhang_shown"] & ~flo, geo, os.path.join(pv, "orange.stl"))
    vol_to_stl(flo, geo, os.path.join(pv, "magenta.stl"))
    sup = ndimage.binary_closing(vols["support"], structure=np.ones((1, 3, 3)), iterations=2) if vols["support"].any() else vols["support"]
    vol_to_stl(sup, geo, os.path.join(pv, "grey.stl"))
    closeups = []
    for k, p in enumerate(probs[:6]):
        if "x_mm" not in p:
            continue
        zmid = (p["z_mm"][0] + p["z_mm"][1]) / 2
        li = int(np.argmin([abs(L[0] - zmid) for L in layers]))
        pad = 4
        box = ((p["x_mm"][0] - pad, p["x_mm"][1] + pad), (p["y_mm"][0] - pad, p["y_mm"][1] + pad))
        if (box[0][1] - box[0][0]) * (box[1][1] - box[1][0]) > 120 * 120:
            continue
        fn = os.path.join(out, f"closeup_{k + 1}_{p['kind']}.png")
        layer_closeup(mesh, layers, cfg, li, box, fn)
        p["closeup"] = os.path.basename(fn)
        closeups.append(fn)
    import vrender
    for nm, (az, el) in (("view_front", (-35, 25)), ("view_back", (145, 25))):
        try:
            vrender.render(pv, os.path.join(out, nm + ".png"), az, el)
        except Exception as e:
            print("render failed", e)
    tot_design = sum(pl["design_mm2"] for pl in per_layer)
    tot_missing = sum(pl["missing_mm2"] for pl in per_layer)
    wb = wobble_check(mesh)
    if wb:
        probs.append(wb)
    rep = {"part": name, "layers": len(layers), "print_time": info.get("time"), "filament_g": info.get("grams"),
           "missing_percent_of_skin": round(100 * tot_missing / max(tot_design, 1e-9), 3),
           "problems": probs}
    rep.update(extra or {})
    json.dump(rep, open(os.path.join(out, "report.json"), "w"), indent=1)
    json.dump([{k: v for k, v in pl.items() if not k.startswith("_")} for pl in per_layer],
              open(os.path.join(out, "layers.json"), "w"))
    return rep


def wobble_check(mesh):
    """tall, skinny parts flex as the nozzle drags past near the top; silk then curls and the nozzle gathers a blob
    (the phaser rifle's 200 mm coil: stopped at 98% by Bambu's nozzle-clump detection, Dec 2026). Geometry can't see
    this, so judge it from height against the narrowest width of the bed footprint."""
    from shapely.geometry import MultiPoint
    lo, hi = mesh.bounds
    H = hi[2] - lo[2]
    try:
        sec = mesh.section(plane_origin=[0, 0, lo[2] + 0.1], plane_normal=[0, 0, 1])
        pts = sec.vertices[:, :2]
        rect = MultiPoint([tuple(p) for p in pts]).minimum_rotated_rectangle
        xy = np.array(rect.exterior.coords)
        e = np.hypot(*np.diff(xy, axis=0).T)
        W = float(min(e[e > 1e-6]))
    except Exception:
        return None
    r = H / max(W, 1e-6)
    if r < 3 or H < 40:
        return None
    sev = "high" if r >= 5 else "medium"
    return {"kind": "wobble", "severity": sev, "z_mm": [round(H * 0.8, 1), round(H, 1)],
            "ratio": round(r, 1),
            "what": f"{H:.0f} mm tall on a {W:.0f} mm footprint ({r:.1f}x) - the top can flex and catch the nozzle "
                    f"(blobs, nozzle clump stop). Add a brim; for silk slow the outer wall near the top"}


def summary(rep):
    L = [f"== {rep['part']} ==  {rep['layers']} layers"
         + (f", {rep['print_time']}, {rep['filament_g']} g" if rep.get('print_time') else "")
         + ("  (supports on)" if rep.get("supports") else "")]
    real = [p for p in rep["problems"] if p["severity"] != "low"]
    lows = len(rep["problems"]) - len(real)
    if not real:
        L.append("  prints clean - nothing missing, no risky overhangs"
                 + (f" ({lows} small overhangs, all fine)" if lows else ""))
    elif lows:
        L.append(f"  (+ {lows} small overhangs, all fine)")
    for p in real:
        loc = f" z {p['z_mm'][0]}-{p['z_mm'][1]} mm" if "z_mm" in p else ""
        extra = ""
        if p["kind"] == "missing":
            extra = f" {p['volume_mm3']} mm3"
        elif p["kind"] == "overhang":
            extra = f" {p['area_mm2']} mm2"
        elif p["kind"] == "wobble":
            loc = ""
        L.append(f"  [{p['severity']}] {p['kind']}{extra}{loc} - {p['what']}")
    return "\n".join(L)


if __name__ == "__main__":
    main()
