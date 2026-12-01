#!/usr/bin/env python3
"""Virtually print a plate that was sliced in Bambu Studio.

usage:  vprint_plate.py plate.gcode.3mf --stl-dir DIR [--out DIR] [--only name ...]

Reads the real Bambu G-code (arcs, features, per-object labels), finds each object's design STL
in --stl-dir by name, lines it up with where it sits on the plate, then runs the same checks as
vprint.py on each object: missing features, droopy overhangs, mid-air islands.
"""
import argparse, json, math, os, re, sys, zipfile
import numpy as np
import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vprint
import bambu_gcode

SUPPORT = vprint.SUPPORT_TYPES


def plate_objects(path):
    """id -> name from slice_info.config (ids match the G-code labels)"""
    z = zipfile.ZipFile(path)
    xml = z.read("Metadata/slice_info.config").decode()
    return {int(i): n for i, n in re.findall(r'<object identify_id="(\d+)" name="([^"]+)"', xml)}


def cfg_from_bambu(sett):
    def f(k, d):
        v = sett.get(k, d)
        if isinstance(v, list):
            v = v[0]
        return float(str(v).rstrip("%"))
    return {"perimeters": int(f("wall_loops", 2)),
            "perimeter_extrusion_width": f("inner_wall_line_width", 0.45),
            "external_perimeter_extrusion_width": f("outer_wall_line_width", 0.42),
            "layer_height": f("layer_height", 0.2),
            "elefant_foot_compensation": f("elefant_foot_compensation", 0.15),
            "support_material": int(f("enable_support", 0))}


def place(mesh, segs_by_layer):
    """turn + move the design so it sits where the printed object is (any angle about Z)"""
    import cv2
    pts = lambda L: np.array([(s[0], s[1]) for s in L if s[5] not in SUPPORT] + [(s[2], s[3]) for s in L if s[5] not in SUPPORT])
    first = pts(segs_by_layer[0][2])
    def span(L):
        p = pts(L[2])
        return 0 if len(p) == 0 else float(np.hypot(*np.ptp(p, axis=0)))
    # line up on the layer with the widest spread (a long lever arm pins the angle down)
    cands = segs_by_layer[2:max(3, len(segs_by_layer) // 2)]
    mid = max(cands, key=span) if cands else segs_by_layer[len(segs_by_layer) // 3]
    midp = pts(mid[2])
    res = 0.5

    def raster(polys, lo, shape):
        img = np.zeros(shape, np.uint8)
        for p in polys:
            q = ((p - lo) / res).astype(np.int32)
            cv2.fillPoly(img, [q], 1)
        return img

    def section_polys(m, z):
        sec = m.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
        if sec is None:
            return []
        return [np.array(d)[:, :2] for d in sec.discrete]

    lo_all = np.minimum(first.min(0), midp.min(0)) - 20
    hi_all = np.maximum(first.max(0), midp.max(0)) + 20
    shape = (int((hi_all[1] - lo_all[1]) / res) + 1, int((hi_all[0] - lo_all[0]) / res) + 1)
    pr = np.zeros(shape, np.uint8)
    for (x0, y0, x1, y1, w, t, o) in [s for s in mid[2] if s[5] not in SUPPORT]:
        cv2.line(pr, tuple(((np.array([x0, y0]) - lo_all) / res).astype(int)),
                 tuple(((np.array([x1, y1]) - lo_all) / res).astype(int)), 1, max(1, int(w / res)))
    zmid = mid[0] - mid[1] / 2
    base = mesh.copy()
    base.apply_translation([0, 0, -base.bounds[0][2]])
    polys0 = section_polys(base, zmid)
    c_print = midp.mean(0)
    best = None
    for ang in range(0, 360, 2):
        r = np.radians(ang)
        R = np.array([[np.cos(r), -np.sin(r)], [np.sin(r), np.cos(r)]])
        P = [p @ R.T for p in polys0]
        if not P:
            continue
        allp = np.concatenate(P)
        off = c_print - (allp.min(0) + allp.max(0)) / 2
        cand = raster([p + off for p in P], lo_all, shape)
        inter = (cand & pr).sum()
        score = inter / max(1, pr.sum())
        if best is None or score > best[0]:
            best = (score, ang, off)
    # fine search round the best angle, then nudge the offset to the best overlap
    score, ang0, _ = best
    for ang in np.arange(ang0 - 2, ang0 + 2.01, 0.25):
        r = np.radians(ang)
        R = np.array([[np.cos(r), -np.sin(r)], [np.sin(r), np.cos(r)]])
        P = [p @ R.T for p in polys0]
        allp = np.concatenate(P)
        off0 = c_print - (allp.min(0) + allp.max(0)) / 2
        for dx in np.arange(-3, 3.01, 0.5):
            for dy in np.arange(-3, 3.01, 0.5):
                off = off0 + [dx, dy]
                sc = (raster([p + off for p in P], lo_all, shape) & pr).sum() / max(1, pr.sum())
                if sc > best[0]:
                    best = (sc, ang, off)
    # last pass: tiny angle/offset steps, scored as overlap both ways (no sliding inside a bigger outline)
    score, ang0, off0 = best
    best2 = None
    for ang in np.arange(ang0 - 0.5, ang0 + 0.501, 0.05):
        r = np.radians(ang)
        R = np.array([[np.cos(r), -np.sin(r)], [np.sin(r), np.cos(r)]])
        P = [p @ R.T for p in polys0]
        for dx in np.arange(-1.0, 1.01, 0.25):
            for dy in np.arange(-1.0, 1.01, 0.25):
                off = off0 + [dx, dy]
                cand = raster([p + off for p in P], lo_all, shape)
                iou = (cand & pr).sum() / max(1, (cand | pr).sum())
                if best2 is None or iou > best2[0]:
                    best2 = (iou, ang, off)
    _, ang, off = best2
    m = base.copy()
    m.apply_transform(trimesh.transformations.rotation_matrix(np.radians(ang), [0, 0, 1]))
    m.apply_translation([off[0], off[1], 0])
    return m, round(float(ang), 2), round(float(1 - score) * 100, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plate")
    ap.add_argument("--stl-dir", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    out = a.out or os.path.join("vprint_out", os.path.basename(a.plate).split(".")[0])
    os.makedirs(out, exist_ok=True)
    text, plate, sett = bambu_gcode.load(a.plate)
    names = plate_objects(a.plate) if a.plate.endswith(".3mf") else {}
    layers, info = bambu_gcode.parse(text, default_obj=next(iter(names)) if len(names) == 1 else None)
    cfg = cfg_from_bambu(sett or {})
    print(f"plate: {len(layers)} layers, {info.get('time')}, {info.get('grams')} g, "
          f"walls {cfg['perimeters']}, supports {'on' if cfg['support_material'] else 'off'}")
    reports = []
    for oid, nm in names.items():
        base = nm.rsplit(".", 1)[0]
        if a.only and base not in a.only:
            continue
        stl = os.path.join(a.stl_dir, nm)
        if not os.path.exists(stl):
            print(f"  {nm}: no design file in {a.stl_dir}, skipping")
            continue
        obj_layers = [[z, h, [s for s in segs if s[6] == oid]] for z, h, segs in layers]
        obj_layers = [L for L in obj_layers if L[2]]
        if not obj_layers:
            continue
        mesh, rot, err = place(trimesh.load(stl, force="mesh"), obj_layers)
        print(f"  {nm}: lined up at {rot} degrees ({err}% of the printed outline not matched)")
        if err > 15:
            print(f"  {nm}: the print doesn't match this design file well - different version or scaled?")
        # the plate z starts at the first layer; the design sits on z=0 already
        rep = vprint.analyze(mesh, obj_layers, cfg, os.path.join(out, base), base, {},
                             extra={"supports": cfg["support_material"] and
                                    any(s[5] in SUPPORT for L in obj_layers for s in L[2]),
                                    "unmatched_percent": err, "turned_deg": rot})
        print(vprint.summary(rep))
        reports.append(rep)
    json.dump({"plate": os.path.basename(a.plate), "info": info, "settings": cfg, "objects": reports},
              open(os.path.join(out, "plate_report.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
