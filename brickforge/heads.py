"""Minifig heads in full colour (v2.9): the printed face becomes coloured inlays, 0.8 mm deep, set into the solid head.

LDraw draws each face as little coloured triangles on the skin of the head. They're unrolled flat, tidied so a 0.4 mm
nozzle can print every line, then rolled back on and cut out of the head, so all the pieces fit together exactly.
Saved as a Bambu Studio project with each colour already on its own filament."""
import json, math, os, re, sys, zipfile
import numpy as np

HEAD = re.compile(r"^(3626[a-c]?|28621)(p[0-9a-z]+|d[0-9a-z]+)$")
R = 5.2                 # mm, head radius (13 LDU)
DEPTH = .8              # mm, how deep the colour goes
MIN_ACROSS = .44        # mm, thinnest line across that a 0.4 nozzle lays down well
MIN_UP = .4             # mm, thinnest line up the head (two 0.2 mm layers)
GAP = 4.0
_data = {}
WHY = ""


def available():
    global WHY
    try:
        import manifold3d, shapely                                        # noqa: F401
        return True
    except Exception as e:
        WHY = str(e)
        return False


def _load(name):
    if name not in _data:
        here = os.path.dirname(os.path.abspath(__file__))
        for base in (getattr(sys, "_MEIPASS", None), here):
            p = base and os.path.join(base, "fixed", name)
            if p and os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    _data[name] = json.load(f)
                break
        else:
            _data[name] = {}
    return _data[name]


def plain_head(number):
    """The blank head this is a print of, or None if it isn't a printed head."""
    m = HEAD.match(number.lower())
    return (m.group(1) if m.group(1) != "3626" else "3626b") if m else None


def face_for(rb_part, ld_part):
    """Library number of a catalogue head's face, or None. Some faces were filed under another number."""
    if ld_part and HEAD.match(ld_part):
        return ld_part
    return _load("head_faces.json").get(rb_part)


def is_printed_head(rb_part):
    return bool(re.match(r"^(3626[a-c]?|28621)p(r|at)", rb_part or ""))


def colour(code):
    """(name, #RRGGBB) of an LDraw colour."""
    if code.lower().startswith("0x2"):
        return "#" + code[3:].upper(), "#" + code[3:].upper()
    n = _load("ld_colours.json").get(code)
    return tuple(n) if n else ("Colour " + code, "#808080")


def coloured_triangles(lib, number):
    """{ldraw colour: (N,3,3) triangles in LDraw units} of the printed bits."""
    out = {}

    def walk(name, M, t, col, depth):
        for raw in (lib.read(name) or "").splitlines():
            k = raw.split()
            if not k or k[0] not in "134" or depth > 30:
                continue
            c = col if k[1] == "16" else k[1]
            if k[0] == "1" and len(k) >= 15:
                v = np.array(k[2:14], float)
                walk(" ".join(k[14:]), M @ v[3:].reshape(3, 3), M @ v[:3] + t, c, depth + 1)
            elif c not in ("16", "24"):
                n = int(k[0])
                p = np.array(k[2:2 + 3 * n], float).reshape(n, 3) @ M.T + t
                out.setdefault(c, []).append(p[:3])
                if n == 4:
                    out[c].append(p[[0, 2, 3]])
    walk(number + ".dat", np.eye(3), np.zeros(3), "16", 0)
    return {c: np.array(v) for c, v in out.items()}


def flat_face(lib, number, body=None):
    """[(hex, name, shapely shape)] - the face unrolled: x = mm round the head (0 = nose), y = mm up."""
    from shapely import affinity, make_valid
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union
    around = math.pi * R
    polys = {}
    for c, T in coloured_triangles(lib, number).items():
        name, hx = colour(c)
        r = np.hypot(T[..., 0], T[..., 2])
        for t in T[(r.min(1) > 8.0) & (T[..., 1].min(1) > -.05)]:         # the skin only
            a = np.arctan2(t[:, 0], -t[:, 2])
            a = a[0] + (a - a[0] + math.pi) % (2 * math.pi) - math.pi     # keep it in one piece across the back
            p = Polygon(np.c_[a * R, (24 - t[:, 1]) * .4])
            if p.area > 1e-7:
                polys.setdefault((hx, name), []).append(p if p.is_valid else p.buffer(0))
    whole = box(-around, 0, around, 9.6)
    faces = []
    for (hx, name), ps in polys.items():
        if hx == body:
            continue
        ps = [affinity.translate(p, d * 2 * around) for p in ps for d in (-1, 0, 1)]
        g = make_valid(unary_union([p.buffer(.004, join_style=2) for p in ps]).buffer(-.003, join_style=2)).intersection(whole).simplify(.004)
        if g.area > .003:
            faces.append((hx, name, g))
    # Real prints are finer than a nozzle: fatten lines and dots that are too thin, little things on top of big ones.
    faces.sort(key=lambda f: -f[2].area)
    fat = [(hx, name, fatten(g).intersection(whole)) for hx, name, g in faces]
    out = []
    for i, (hx, name, g) in enumerate(fat):
        for _, _, over in fat[i + 1:]:
            hulls = [q.convex_hull.buffer(.12) for q in getattr(g, "geoms", [g])]   # keep a printable rim round a glint in an eye
            for p in getattr(over, "geoms", [over]):
                if .02 < p.area < .5 and p.distance(g) < .02 and any(q.contains(p) for q in hulls):
                    g = g.union(p.buffer(.36, quad_segs=6))
        for _, _, over in fat[i + 1:]:
            g = g.difference(over)
        g = g.buffer(-.03, quad_segs=3).buffer(.03, quad_segs=3)                                   # drop slivers left between colours
        if g.area > .02:
            out.append((hx, name, g))
    return out


def fatten(g):
    """Bring anything thinner than the printer can manage up to MIN_ACROSS wide / MIN_UP tall."""
    from shapely import affinity
    from shapely.geometry import Point
    from shapely.ops import unary_union
    k = MIN_ACROSS / MIN_UP
    s = affinity.scale(g, 1, k, origin=(0, 0))                           # so one round brush does both directions
    h = MIN_ACROSS / 2
    thick = s.buffer(-h * .97, quad_segs=6).simplify(.003).buffer(h, quad_segs=6)
    thin = s.difference(thick.buffer(.02))
    bits = [thick.intersection(s.buffer(.02)), s]
    for p in getattr(thin, "geoms", [thin]):
        if p.geom_type != "Polygon" or p.area < 1e-3:
            continue
        if p.distance(thick) < .05 and max(Point(q).distance(thick) for q in p.exterior.coords) < .32:
            continue                                                      # just a corner or a pointy end - leave it sharp
        half, step = 0.0, .02                                             # half its width, where it's widest
        while half < h and not p.buffer(-(half + step), quad_segs=2).is_empty:
            half += step
        if half + .01 < h:
            bits.append(p.buffer(h - half, quad_segs=6))
    return affinity.scale(unary_union(bits).simplify(.004), 1, 1 / k, origin=(0, 0))


def _roll(poly):
    """A flat shape wrapped back round the head, from inside it to just outside."""
    import manifold3d as m3
    from shapely.geometry import box
    from shapely.geometry.polygon import orient
    parts = []
    x0, _, x1, _ = poly.bounds
    w = 2 * math.pi * R / 60                                       # 6 degree strips, so straight edges follow the curve

    def bend(v):
        r, t = 1.5 + v[:, 2], v[:, 0] / R
        return np.c_[r * np.sin(t), -r * np.cos(t), v[:, 1]]
    for i in range(math.floor(x0 / w), math.ceil(x1 / w)):
        g = poly.intersection(box(i * w, 0, (i + 1) * w, 10))
        rings = []
        for p in getattr(g, "geoms", [g]):
            if p.geom_type == "Polygon" and p.area > 1e-5:
                p = orient(p)                                             # outline one way round, holes the other
                rings += [np.array(q.coords)[:-1] for q in (p.exterior, *p.interiors)]
        if rings:
            parts.append(m3.CrossSection(rings).extrude(R + 1 - 1.5).warp_batch(bend))
    return m3.Manifold.batch_boolean(parts, m3.OpType.Add) if parts else m3.Manifold()


def _core():
    """The middle of the head, DEPTH in from the skin - colour stops here."""
    import manifold3d as m3
    from shapely.geometry import Polygon, box
    from shapely.geometry.polygon import orient
    a = np.linspace(0, math.pi / 2, 24)
    top = [(3.2 + 2 * math.cos(t), 8 + 1.6 * math.sin(t)) for t in a]
    bot = [(3.2 + 2 * math.cos(t), 2.8 - 1.6 * math.sin(t)) for t in a[::-1]]
    skin = Polygon([(-5.2, 5)] + [(-x, z) for x, z in top] + top[::-1] + bot[::-1] + [(-x, z) for x, z in bot])
    g = orient(skin.buffer(0).buffer(-DEPTH).intersection(box(0, 0, 9, 20)))
    return m3.CrossSection([np.array(g.exterior.coords)[:-1]]).revolve(128)


def head_parts(lib, number, body=("Yellow", "#F2CD37"), stud=0.0, tube=0.0):
    """[(colour name, hex, V, F)], body first - or None if this print has nothing on it we can use."""
    import manifold3d as m3
    import ldraw_core as core
    plain = plain_head(number)
    if not plain:
        return None
    if not lib.has_part(plain + ".dat"):
        plain = "3626b"
    body = (body[0], body[1].upper())
    face = flat_face(lib, number, body[1])
    if not face:
        return None
    V, F, o, _, _ = core.solid_part(lib, plain, stud, tube)
    head = m3.Manifold(m3.Mesh(V.astype(np.float32), F.astype(np.uint32)))
    if head.status() != m3.Error.NoError or head.is_empty():
        raise RuntimeError("the plain head isn't solid")
    # The colours already share exact borders while flat, so each is rolled on by itself, and the head has the lot cut
    # out in one go. (Cutting them out one after another left slivers that snowballed on busy faces.)
    from shapely.ops import unary_union
    core, out, kept = _core(), [], []
    for hx, name, g in face:
        piece = (_roll(g) ^ head) - core
        bits = [b for b in piece.decompose() if b.volume() > .004]
        if bits:
            out.append((name, hx, m3.Manifold.batch_boolean(bits, m3.OpType.Add) if len(bits) > 1 else bits[0]))
            kept.append(g)
    if not out:
        return None
    left = head - (_roll(unary_union(kept)) - core)
    crumbs = left.decompose()
    if len(crumbs) > 1:
        left = max(crumbs, key=lambda b: b.volume())
    mesh = lambda m: (np.asarray(m.to_mesh().vert_properties[:, :3], float), np.asarray(m.to_mesh().tri_verts, np.int64))
    return [(*body, *mesh(left))] + [(n, h, *mesh(p)) for n, h, p in out]


# ---------------------------------------------------------------- Bambu Studio project
def _project(cols):
    """Glen's H2D settings (from Plate Maker, tested in Bambu Studio), for this many filaments."""
    t = _load("h2d_project.json")
    n = len(cols)
    p = json.loads(json.dumps({**t["base"], **t.get(str(min(n, 4)), {})}))
    if n > 4:                                                             # more than one AMS: carry the 4th along
        for k, v in t["4"].items():
            v3 = t["3"].get(k)
            if isinstance(v, list) and isinstance(v3, list) and len(v) > len(v3):
                p[k] = v + v[len(v3) - len(v):] * (n - 4)
    p["filament_colour"] = [c.upper() for c in cols]
    p.update(filament_map=["2"] * n, filament_map_mode="Manual", curr_bed_type="Textured PEI Plate", filament_map_2=["1"] * n,
             filament_nozzle_map=["1"] * n, flush_multiplier=["1", "1"], flush_multiplier_fast=["1.2", "1.2"],
             extruder_nozzle_stats=["Standard#1", "Standard#1"])
    p["flush_volumes_matrix"] = ["0" if i == j else "280" for _ in range(2) for i in range(n) for j in range(n)]
    p["wipe_tower_x"], p["wipe_tower_y"] = ["35"], ["150"]
    return p


def write_project(path, heads, title="BrickForge heads"):
    """heads: [(name, [(colour, hex, V, F)], how many)] -> one ready-coloured 3MF. Returns [(colour, hex)] by filament."""
    from ldraw_core import _esc
    X = '<?xml version="1.0" encoding="UTF-8"?>\n'
    fil = []
    for _, parts, _ in heads:                                             # head colours first, then most used
        if parts[0][:2] not in fil:
            fil.append(parts[0][:2])
    use = {}
    for _, parts, n in heads:
        for q in parts[1:]:
            use[q[:2]] = use.get(q[:2], 0) + n
    fil += [c for c in sorted(use, key=lambda c: -use[c]) if c not in fil]
    hexes, names = [], []
    for n, h in fil:                                                      # the same shade under two names is one filament
        if h not in hexes:
            hexes.append(h); names.append(n)
    slot = {h: i for i, h in enumerate(hexes)}
    total = sum(n for _, _, n in heads)
    cols = max(1, math.ceil(math.sqrt(total)))
    pitch = 2 * R + GAP
    cx, cy = 187.5, 160.0
    objs, items, cfg, oid, spot = [], [], [], 1, 0
    for name, parts, n in heads:
        ids, ps = [], []
        for col, hx, V, F in parts:
            oid += 1
            ids.append(oid)
            objs.append(f'<object id="{oid}" name="{_esc(col)}" type="model" pid="1" pindex="{slot[hx]}"><mesh><vertices>'
                        + "".join(f'<vertex x="{a:.5f}" y="{b:.5f}" z="{c:.5f}"/>' for a, b, c in V) + "</vertices><triangles>"
                        + "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in F) + "</triangles></mesh></object>\n")
            ps.append(f'<part id="{oid}" subtype="normal_part"><metadata key="name" value="{_esc(col)}"/>'
                      '<metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>'
                      f'<metadata key="extruder" value="{slot[hx] + 1}"/></part>\n')
        for _ in range(n):
            oid += 1
            objs.append(f'<object id="{oid}" name="{_esc(name)}" type="model"><components>'
                        + "".join(f'<component objectid="{k}"/>' for k in ids) + "</components></object>\n")
            x = cx + (spot % cols - (min(cols, total) - 1) / 2) * pitch
            y = cy + (spot // cols - (math.ceil(total / cols) - 1) / 2) * pitch
            spot += 1
            items.append(f'<item objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 {x:.4f} {y:.4f} 0" printable="1"/>')
            cfg.append(f'<object id="{oid}"><metadata key="name" value="{_esc(name)}"/><metadata key="extruder" value="{slot[parts[0][1]] + 1}"/>\n'
                       + "".join(ps) + "</object>\n")
    base = "".join(f'<base name="{_esc(n)}" displaycolor="{h}FF"/>' for n, h in zip(names, hexes))
    model = (X + '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
             'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021"><metadata name="Application">BambuStudio-02.08.02.61</metadata>'
             f'<metadata name="BambuStudio:3mfVersion">1</metadata><metadata name="Title">{_esc(title)}</metadata>'
             f'<resources><basematerials id="1">{base}</basematerials>\n{"".join(objs)}</resources><build>{"".join(items)}</build></model>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", X + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
                   'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" '
                   'ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", X + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship '
                   'Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", X + "<config>\n" + "".join(cfg) + "</config>")
        z.writestr("Metadata/project_settings.config", json.dumps(_project(hexes), indent=1))
    return list(zip(names, hexes))


def plates(heads, slots=4):
    """Share heads out so each plate needs no more filaments than one AMS holds (a very colourful head gets its own)."""
    out = []
    for h in sorted(heads, key=lambda h: -len({q[1] for q in h[1]})):
        want = {q[1] for q in h[1]}
        fits = [p for p in out if len(p[0] | want) <= slots]
        best = min(fits, key=lambda p: len(p[0] | want) - len(p[0]), default=None)
        if best:
            best[0].update(want); best[1].append(h)
        else:
            out.append((set(want), [h]))
    return [p[1] for p in out]
