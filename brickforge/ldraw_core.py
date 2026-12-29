"""BrickForge core: turns an LDraw part into a printable STL.

Reads the LDraw parts library straight out of a zip file, flattens a part
into triangles (following the library's face-direction rules), applies the
stud/tube fit adjustments, cleans the mesh and writes a binary STL in mm.
"""
import io, math, os, re, struct, zipfile
import numpy as np

LDU = 0.4  # 1 LDraw unit = 0.4 mm

# Primitives whose width gets adjusted by the fit settings
STUD_NAMES = re.compile(r"^(stud|stud2|stud2a|stud-logo\d*|stud2-logo\d*)\.dat$")
TUBE_NAMES = re.compile(r"^stud4[a-z0-9]*\.dat$")
STUD_DIA = 4.8   # mm, LDraw stud.dat (radius 6 LDU)
TUBE_DIA = 6.4   # mm, LDraw stud4.dat outer (radius 8 LDU)
LDRAW_STUD_H = 1.6  # mm, LDraw stud.dat height (4 LDU)
STUD_HEIGHT = 1.7   # mm, real LEGO stud height - LDraw draws them 0.1 mm short
                    # (the hand-made 6205 used 1.7 and fitted best; 1.6 prints a layer short)


class Library:
    """The LDraw library, read from a zip (or a folder) containing ldraw/parts and ldraw/p."""

    def __init__(self, path):
        self.path = path
        self.files = {}      # lookup name -> archive member / file path
        self._text = {}
        self._zip = None
        if os.path.isdir(path):
            self._scan_dir(path)
        else:
            self._zip = zipfile.ZipFile(path)
            self._scan_zip()
        self.index = None

    # ---- file lookup ----
    def _add(self, rel, member):
        rel = rel.lower()
        parts = rel.split("/")
        # roots in priority order: parts/ then p/
        for root, prio in (("parts", 0), ("p", 1)):
            if root in parts:
                i = parts.index(root)
                key = "/".join(parts[i + 1:])
                if key and (key not in self.files or self.files[key][0] > prio):
                    self.files[key] = (prio, member)
                return

    def _scan_zip(self):
        for name in self._zip.namelist():
            if name.lower().endswith(".dat"):
                self._add(name, name)
            elif name.lower().endswith("parts_index.tsv"):
                self._index_member = name

    def _scan_dir(self, root):
        for dp, _, fns in os.walk(root):
            for fn in fns:
                full = os.path.join(dp, fn)
                rel = os.path.relpath(full, root).replace("\\", "/")
                if fn.lower().endswith(".dat"):
                    self._add(rel, full)

    def read(self, name):
        key = name.strip().replace("\\", "/").lower()
        if key in self._text:
            return self._text[key]
        hit = self.files.get(key)
        if hit is None:
            return None
        member = hit[1]
        if self._zip:
            data = self._zip.read(member)
        else:
            with open(member, "rb") as f:
                data = f.read()
        text = data.decode("utf-8", errors="replace")
        self._text[key] = text
        return text

    def has_part(self, number):
        return number.lower() in self.files and self.files[number.lower()][0] == 0

    # ---- part list / search ----
    def load_index(self):
        """List of (number, description) for every top-level part."""
        if self.index is not None:
            return self.index
        idx = []
        member = getattr(self, "_index_member", None)
        if member:
            for line in self._zip.read(member).decode("utf-8").splitlines():
                f = line.split("\t")
                if len(f) >= 3:
                    idx.append((f[0], f[1], f[2]))
                elif len(f) == 2:
                    idx.append((f[0], "Other", f[1]))
        else:
            for key, (prio, _) in self.files.items():
                if prio == 0 and "/" not in key:
                    desc, cat = parse_header(self.read(key) or "")
                    idx.append((key[:-4], cat, desc))
            idx.sort(key=lambda x: _natural(x[0]))
        self.index = idx
        return idx

    def categories(self, plain_only=True):
        from collections import Counter
        c = Counter(cat for n, cat, d in self.load_index() if not plain_only or is_plain(cat, d))
        return sorted(c.items(), key=lambda x: x[0].lower())

    def browse(self, category=None, words="", plain_only=True, limit=5000):
        """Parts in a category (None = all), filtered by search words, as (num, cat, desc)."""
        words = words.strip()
        if words:
            pool = self.search(words, limit=100000)
        else:
            pool = sorted(self.load_index(),
                          key=lambda x: (_natural(" ".join(x[2].lstrip("~=_|").lower().split())), _natural(x[0])))
        out = [p for p in pool
               if (category is None or p[1] == category) and (not plain_only or is_plain(p[1], p[2]))]
        return out[:limit]

    def search(self, words, limit=500):
        phrase = " ".join(words.lower().split())
        words = phrase.split()
        if not words:
            return []
        exact, rest = [], []
        for num, cat, desc in self.load_index():
            hay = " ".join((num + " " + desc).lower().split())
            toks = set(re.findall(r"[a-z0-9.]+", hay))
            # numbers must match a whole number (so "6" doesn't match "16"); words can match part
            if all((w in toks) if w.isdigit() else (w in hay) for w in words):
                (exact if phrase in hay or num == phrase else rest).append((num, cat, desc))
        def rank(item):
            num, cat, desc = item
            d = " ".join(desc.lower().split())
            return (desc.startswith("~"), not d.startswith(phrase), len(d))
        out = sorted(exact, key=rank) + sorted(rest, key=rank)
        return out[:limit]

    def components(self, number, depth=0):
        """If a part file is just an assembly of other parts (e.g. a train base 'complete' with
        wheels and magnets fitted), return [(part, ldraw_colour, count)], else None.
        Colour 16 means 'same colour as the assembly'."""
        text = self.read(number + ".dat")
        if not text:
            return None
        out = {}
        for raw in text.splitlines():
            tok = raw.split()
            if not tok or tok[0] in ("0", "2", "5"):
                continue
            if tok[0] in ("3", "4"):
                return None                    # has its own geometry - a real single part
            if tok[0] == "1" and len(tok) >= 15:
                sub = " ".join(tok[14:]).replace("\\", "/").lower()
                if "/" in sub or not self.has_part(sub):
                    return None                # uses subparts/primitives - a real single part
                key = (sub[:-4], int(tok[1]) if tok[1].isdigit() else 16)
                out[key] = out.get(key, 0) + 1
        if len(out) == 1 and sum(out.values()) == 1:
            # just points at another file ("~Moved to ...") - if that's an assembly, so is this.
            # Missing this left standard minifig legs and torsos fused in one lump until v2.6.
            return self.components(next(iter(out))[0], depth + 1) if depth < 5 else None
        if not out:
            return None
        return [(p, c, n) for (p, c), n in out.items()]

    def follow_moved(self, number):
        """3023 ('~Moved to 3023b') -> 3023b."""
        for _ in range(5):
            d = self.description(number)
            m = re.match(r"~Moved to (\S+)", d)
            if not m or not self.has_part(m.group(1).lower() + ".dat"):
                return number
            number = m.group(1).lower()
        return number

    def description(self, number):
        text = self.read(number + ".dat") or ""
        first = text.split("\n", 1)[0].strip()
        return first[1:].strip() if first.startswith("0") else ""

    def resolve(self, number):
        """Part number as typed -> library file name, or list of suggestions."""
        n = number.strip().lower()
        if n.endswith(".dat"):
            n = n[:-4]
        if self.has_part(n + ".dat"):
            return n, []
        # suggestions: same number with a mould letter / suffix
        sugg = [k[:-4] for k, (p, _) in self.files.items()
                if p == 0 and "/" not in k and re.match(re.escape(n) + r"[a-z]?[0-9]*\.dat$", k)]
        return None, sorted(sugg, key=_natural)[:20]


def parse_header(text):
    """(description, category) from the top of a part file."""
    lines = text.split("\n", 60)
    first = lines[0].strip() if lines else ""
    desc = first[1:].strip() if first.startswith("0") else ""
    cat = None
    for ln in lines[1:60]:
        t = ln.strip()
        if t.startswith("0 !CATEGORY"):
            cat = t[len("0 !CATEGORY"):].strip()
            break
    if not cat:
        word = desc.lstrip("~_=|").split(" ", 1)[0] if desc else ""
        cat = word or "Other"
    if desc.startswith("~Moved"):
        cat = "Moved"
    return desc, cat


HIDE_CATS = {"Sticker", "Sticker Shortcut", "Obsolete", "Moved"}


def is_plain(cat, desc):
    """True for normal, unprinted, current parts."""
    # ~ old/hidden, = alias of another number (same shape), _ colour-specific copy
    if cat in HIDE_CATS or desc[:1] in ("~", "=", "_", "|"):
        return False
    d = desc.lower()
    return not any(w in d for w in (" pattern", "sticker", "(obsolete)"))


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


class Flattener:
    def __init__(self, lib, stud_adjust=0.0, tube_adjust=0.0):
        self.lib = lib
        self.stud_scale = (STUD_DIA + stud_adjust) / STUD_DIA
        self.tube_scale = (TUBE_DIA + tube_adjust) / TUBE_DIA
        self.stud_hscale = STUD_HEIGHT / LDRAW_STUD_H
        self.cache = {}
        self.missing = set()

    def flatten(self, name, depth=0):
        """Triangles of a file in its own coordinates, facing outward. (N,3,3) array."""
        key = name.strip().replace("\\", "/").lower()
        if key in self.cache:
            return self.cache[key]
        text = self.lib.read(key)
        if text is None:
            self.missing.add(key)
            self.cache[key] = np.zeros((0, 3, 3))
            return self.cache[key]
        if depth > 40:
            return np.zeros((0, 3, 3))

        own = []          # triangles from this file
        kids = []         # transformed child triangle arrays
        ccw = True
        invert_next = False
        for raw in text.splitlines():
            tok = raw.split()
            if not tok:
                continue
            t = tok[0]
            if t == "0":
                if len(tok) >= 3 and tok[1] == "BFC":
                    rest = [x.upper() for x in tok[2:]]
                    if "INVERTNEXT" in rest:
                        invert_next = True
                    if "CW" in rest:
                        ccw = False
                    if "CCW" in rest:
                        ccw = True
                continue
            if t == "1" and len(tok) >= 15:
                try:
                    v = [float(x) for x in tok[2:14]]
                except ValueError:
                    invert_next = False
                    continue
                sub = " ".join(tok[14:])
                pos = np.array(v[0:3])
                M = np.array(v[3:12]).reshape(3, 3)
                base = sub.replace("\\", "/").lower().split("/")[-1]
                if STUD_NAMES.match(base) and (self.stud_scale != 1.0 or self.stud_hscale != 1.0):
                    # stud.dat sits on y=0 and rises to y=-4, so a y scale grows it upward only
                    M = M @ np.diag([self.stud_scale, self.stud_hscale, self.stud_scale])
                elif TUBE_NAMES.match(base) and self.tube_scale != 1.0:
                    M = M @ np.diag([self.tube_scale, 1.0, self.tube_scale])
                child = self.flatten(sub, depth + 1)
                if len(child):
                    tr = child @ M.T + pos
                    flip = invert_next ^ (np.linalg.det(M) < 0)
                    if flip:
                        tr = tr[:, ::-1, :]
                    kids.append(tr)
                invert_next = False
                continue
            if t == "3" and len(tok) >= 11:
                try:
                    p = np.array([float(x) for x in tok[2:11]]).reshape(3, 3)
                except ValueError:
                    continue
                own.append(p if ccw else p[::-1])
            elif t == "4" and len(tok) >= 14:
                try:
                    p = np.array([float(x) for x in tok[2:14]]).reshape(4, 3)
                except ValueError:
                    continue
                a, b = p[[0, 1, 2]], p[[0, 2, 3]]
                if not ccw:
                    a, b = a[::-1], b[::-1]
                own.extend([a, b])
            invert_next = False if t in "2345" else invert_next

        parts = ([np.array(own)] if own else []) + kids
        res = np.concatenate(parts) if parts else np.zeros((0, 3, 3))
        self.cache[key] = res
        return res


def clean_mesh(tris_mm, weld=1e-3):
    """Weld vertices, drop degenerate/duplicate/back-to-back faces.
    Returns (vertices, faces, open_edge_count)."""
    pts = tris_mm.reshape(-1, 3)
    q = np.round(pts / weld).astype(np.int64)
    uq, inv = np.unique(q, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    verts = np.zeros((len(uq), 3))
    np.add.at(verts, inv, pts)
    cnt = np.bincount(inv, minlength=len(uq))[:, None]
    verts /= cnt
    F = inv.reshape(-1, 3)
    # degenerate (repeated index or zero area)
    ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    F = F[ok]
    a = verts[F[:, 1]] - verts[F[:, 0]]
    b = verts[F[:, 2]] - verts[F[:, 0]]
    area = np.linalg.norm(np.cross(a, b), axis=1)
    F = F[area > 1e-9]
    # duplicates: same vertex set. Same direction -> keep one; opposite -> internal wall, drop both
    srt = np.sort(F, axis=1)
    # canonical rotation to detect direction
    def canon(f):
        i = np.argmin(f, axis=1)
        r = np.stack([f[np.arange(len(f)), i], f[np.arange(len(f)), (i + 1) % 3],
                      f[np.arange(len(f)), (i + 2) % 3]], axis=1)
        return r
    c = canon(F)
    direction = (c[:, 1] == srt[:, 1])  # True if ascending order after min
    keys = {}
    for k, (s, d) in enumerate(zip(map(tuple, srt), direction)):
        keys.setdefault(s, [0, 0, None, None])
        e = keys[s]
        if d:
            e[0] += 1; e[2] = k if e[2] is None else e[2]
        else:
            e[1] += 1; e[3] = k if e[3] is None else e[3]
    keep = []
    for s, (nf, nb, kf, kb) in keys.items():
        m = min(nf, nb)
        nf -= m; nb -= m
        if nf > 0:
            keep.append(kf)
        elif nb > 0:
            keep.append(kb)
    F = F[sorted(keep)]
    # open edges
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    es = np.sort(e, axis=1)
    _, ecount = np.unique(es, axis=0, return_counts=True)
    open_edges = int(np.sum(ecount == 1))
    # drop unused vertices
    used = np.unique(F)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    return verts[used], remap[F], open_edges


# Parts whose LDraw shape doesn't fit the real thing, replaced by hand-made meshes in fixed/.
# 2x6x2 vertical windscreen frame 17454 (Dave's train, Nov 2026): LDraw draws its glass (17457)
# touching the frame with no gap at all, so a printed frame was too tight for the real glass.
# The fixed frame has 0.2 mm of room wherever the glass touches it. The glass isn't printed.
FIXED_PARTS = {n: "windscreen_2x6x2_vertical_frame" for n in ("17454", "17454c01", "17454c02")}
FIXED_NOTES = {"windscreen_2x6x2_vertical_frame": "frame with room for the real LEGO glass (17457) - glass not printed"}
# Minifigure joints (v2.6): LDraw draws them with no clearance and open seams, so they'd neither fit nor
# turn. Made by fixed/make_minifig_joints.py. All moulds/prints of a piece share one shape.
MINIFIG = {}        # library number -> (plain modern number, fixed mesh)
for _nums, _plain, _mesh in (("3815 3815b", "3815b", "hips"), ("3816 3816b 3816c 20461 20461b", "3816c", "leg_right"),
                             ("3817 3817b 3817c 20460 20460b", "3817c", "leg_left"),
                             ("37365", "37365", "leg_medium_right"), ("37366", "37366", "leg_medium_left"),
                             ("87775", "87775", "leg_long_left"), ("87776", "87776", "leg_long_right"),
                             ("99100", "99100", "leg_long_open_left"), ("99101", "99101", "leg_long_open_right"),
                             ("973", "973", "torso"), ("3818", "3818", "arm_right"), ("3819", "3819", "arm_left"),
                             ("3820", "3820", "hand"), ("3899 6264", "3899", "cup")):
    for _n in _nums.split():
        MINIFIG[_n] = (_plain, "minifig_" + _mesh)


def minifig_piece(number):
    """(plain number, fixed mesh) if this is a jointed minifig piece, printed versions included."""
    m = re.match(r"^(\d+[a-c]?)(?:[pd][0-9a-z]+)?$", number.lower())
    return MINIFIG.get(m.group(1)) if m else None


# Neck fit (v2.9): the old 4.76 mm neck was really loose in real LEGO heads (Glen, Dec 2026). The neck is now this
# wide, and the hole in printed heads is opened to the same size - the pairing that already worked at 4.76.
NECK_DIA = 5.05         # matches the +0.25 mm his studs need on the same printer
OLD_NECK = 4.76
HEADS = re.compile(r"^(3626[a-c]?|28621)(p[0-9a-z]+|d[0-9a-z]+)?$")


def _solid(V, F):
    import manifold3d as m3
    m = m3.Manifold(m3.Mesh(np.asarray(V, np.float32), np.asarray(F, np.uint32)))
    if m.status() != m3.Error.NoError or m.is_empty():
        raise ValueError("not solid")
    return m


def _mesh_of(m):
    me = m.to_mesh()
    return np.asarray(me.vert_properties[:, :3], float), np.asarray(me.tri_verts, np.int64)


def fit_neck(V, F, dia=None):
    """The torso with a clean round neck this wide, and a bevel so the head finds it."""
    import manifold3d as m3
    r, top = (dia or NECK_DIA) / 2, V[:, 2].max()
    base = top - 4.8                                       # shoulders
    C = m3.Manifold.cylinder
    m = _solid(V, F).trim_by_plane((0, 0, -1), -(base + .02))
    m = m + C(4.8 + .4 - .3, r, r, 96).translate([0, 0, base - .4]) + C(.3, r, r - .3, 96).translate([0, 0, top - .3])
    return _mesh_of(m)


def fit_head_hole(V, F, dia=None):
    """A head (z up, on the bed) with its hole opened to take that neck."""
    import manifold3d as m3
    r = (dia or NECK_DIA) / 2
    if 2 * r <= OLD_NECK + .01:                            # the library's own hole already suits the old neck
        return V, F
    C = m3.Manifold.cylinder
    m = _solid(V, F)
    return _mesh_of(m - C(7.5, r, r, 96).translate([0, 0, -.1]) - C(.4, r + .3, r - .1, 96).translate([0, 0, -.1]))


PREVIEW_STANDIN = {"windscreen_2x6x2_vertical_frame": "17454"}   # light library version for the preview


def _fixed_path(name):
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (getattr(sys, "_MEIPASS", None), here):
        if base:
            p = os.path.join(base, "fixed", name + ".npz")
            if os.path.exists(p):
                return p
    return None


def fixed_part(number):
    """Name of the hand-made replacement for this part, if there is one."""
    n = number.lower()
    if n.endswith(".dat"):
        n = n[:-4]
    name = FIXED_PARTS.get(n) or (minifig_piece(n) or (None, None))[1]
    return name if name and _fixed_path(name) else None


UNDERSIDE_CLEARANCE = 0.25   # mm of room above a stud tip when the piece below is pushed home
FLAT_CLEARANCE = 0.5         # ...where the roof is thick enough (plates, tiles): real studs carry a raised logo and
                             # printed ceilings droop a little, so 0.25 still held pieces up (v3.0)
POCKET_TOP = 2.4             # slopes: how high each stud's own space goes
POCKET_SKIN = 0.5            # ...but always leave this much slope above it


def deepen_underside(verts, faces, whole_roof=True):
    """LDraw draws a plate's underside only 1.6 mm deep - exactly as deep as its studs are tall - so
    with real-height studs (1.7 mm) and a printer's slightly fat top surfaces, stacked plates and tiles
    sat on their stud tips and left a gap (Dave, Nov 2026). Real LEGO plates are hollowed deeper. This
    raises any underside 'roof' that sits less than a stud height + clearance above the bottom."""
    v = verts.copy()
    zmin = v[:, 2].min()
    zmax = v[:, 2].max()
    low, high = zmin + STUD_HEIGHT + UNDERSIDE_CLEARANCE, zmin + STUD_HEIGHT + FLAT_CLEARANCE
    tri = v[faces]
    zs = tri[:, :, 2]
    flat = (zs.max(1) - zs.min(1)) < 1e-4
    zf = np.round(zs[:, 0], 4)
    try:
        from ldraw_seal import Occupancy
        occ = Occupancy(verts, faces)
    except Exception:
        return v
    w = np.array([[1/3, 1/3, 1/3], [.6, .2, .2], [.2, .6, .2], [.2, .2, .6], [.45, .45, .1], [.1, .45, .45], [.45, .1, .45]])
    vmaxz = np.full(len(v), -np.inf)
    np.maximum.at(vmaxz, faces.ravel(), np.repeat(zs.max(1), 3))
    for zr in np.unique(zf[flat]):
        if not (zmin + 1.2 < zr < low - 1e-3):
            continue
        group = np.nonzero(flat & (zf == zr))[0]
        pts = np.einsum('kj,fjc->fkc', w, tri[group]).reshape(-1, 3)
        below = occ.inside(pts - [0, 0, 0.05]).reshape(len(group), -1)
        above = occ.inside(pts + [0, 0, 0.05]).reshape(len(group), -1)
        roof = (above.mean(1) >= 0.5) & ((~below).mean(1) >= 0.3)
        if not roof.any():
            continue
        # go the full way up only if there's a good solid top over all of it (not under a slope)
        top = pts.reshape(len(group), -1, 3)[roof].reshape(-1, 3)
        top[:, 2] = high + 0.75
        if occ.inside(top).mean() <= 0.97 or occ.inside(top - [0, 0, 0.4]).mean() <= 0.97:
            continue                                       # stud_pockets() does these: moving corners here tore the
        target = high                                      # front tubes off the slopes (3297, Dave, Dec 2026)
        # the top must stay at least 0.8 mm thick over the new roof
        if zmax - target < 0.8 + STUD_HEIGHT * (zmax - zmin > 3.2 + STUD_HEIGHT - 0.3 and False):
            continue
        roof_area = 0.0
        # move every corner at this height that has nothing above it (roof, tube tops, inner walls)
        at = np.isclose(v[:, 2], zr, atol=1e-4) & (vmaxz <= zr + 1e-4)
        # ...and every corner of the roof itself, or it ends up slanted (round plates, curved slopes: v2.8)
        if whole_roof:
            at[np.unique(faces[group[roof]])] = True
        if at.sum() == 0:
            continue
        v[at, 2] = target
    return v


def stud_pockets(V, F):
    """Room for every stud under a sloping ceiling (v3.0). LDraw's slopes come down to stud height or lower right at
    the front edge, so the slope sat on the plate's front studs and tipped up. Cuts each stud's space up to
    POCKET_TOP, but never closer than POCKET_SKIN to the outside. Needs a sealed part sitting on z=0 and manifold3d."""
    import manifold3d as m3
    m = _solid(V, F)
    if m.status() != m3.Error.NoError or m.volume() <= 0:
        return V, F
    mn, mx = V.min(0), V.max(0)
    if mx[2] < 2.9:
        return V, F
    cut = []
    cyl = lambda x, y, r, z0, z1: m3.Manifold.cylinder(z1 - z0, r, r, 48).translate([x, y, z0])
    for x in np.arange(mn[0] + 4, mx[0] - 3.9, 4):
        for y in np.arange(mn[1] + 4, mx[1] - 3.9, 4):
            if (m ^ cyl(x, y, 2.3, .05, 1.2)).volume() > .02:      # not somewhere a stud goes
                continue
            if (m ^ cyl(x, y, 2.38, 1.2, 2.1)).volume() < .01:     # already has the room
                continue
            probe = cyl(x, y, 2.45, 1.0, 3.6)
            tool = cyl(x, y, 2.45, 1.5, POCKET_TOP)
            for bit in (probe - m).decompose():                    # the open air above the slope
                b = bit.bounding_box()
                if b[5] > 3.59 and b[2] > 1.05:
                    tool -= bit.translate([0, 0, -POCKET_SKIN])
                    tool -= bit.translate([0, 0, -POCKET_SKIN / 2])
            cut.append(tool)
    if not cut:
        return V, F
    out = m - m3.Manifold.batch_boolean(cut, m3.OpType.Add)
    bits = out.decompose()
    if len(bits) > len(m.decompose()):                             # crumbs left between two cuts
        bits = [b for b in bits if b.volume() > .05]
        out = m3.Manifold.batch_boolean(bits, m3.OpType.Add) if len(bits) > 1 else bits[0]
    return _mesh_of(out)


def tube_posts(V, F):
    """Stronger tubes (v3.1): above the bit a stud can reach, tall thin tubes are filled in and joined firmly to the
    ceiling, so they don't snap off when a printed piece is pulled apart. The bottom POCKET_TOP mm stays hollow."""
    import manifold3d as m3
    m = _solid(V, F)
    mn, mx = V.min(0), V.max(0)
    if mx[2] < 5.5:
        return V, F
    cyl = lambda x, y, r, z0, z1: m3.Manifold.cylinder(z1 - z0, r, r, 48).translate([x, y, z0])

    def ring(x, y, z0, z1):
        g = cyl(x, y, 3.0, z0, z1) - cyl(x, y, 2.65, z0 - .1, z1 + .1)
        return (g ^ m).volume() / g.volume()
    add = []
    for x in np.arange(mn[0] + 4, mx[0] - 3.9, 4):
        for y in np.arange(mn[1] + 4, mx[1] - 3.9, 4):
            if (m ^ cyl(x, y, 2.2, .3, 1.5)).volume() > .02 or ring(x, y, .3, 1.5) < .97:
                continue                                           # not a tube
            low = POCKET_TOP
            while low < mx[2] and (m ^ cyl(x, y, 2.2, low, low + .2)).volume() < .01:
                low += .2
            if low < POCKET_TOP + .5 or low > mx[2] - 1 or min(ring(x, y, z, z + .1) for z in np.arange(1.5, low, .4)) < .8:
                continue                                           # nothing to fill, open at the top, or a hole across it
            for bit in (cyl(x, y, 3.0, POCKET_TOP, mx[2] + 1) - m).decompose():
                b = bit.bounding_box()
                if b[2] < low and b[5] < mx[2] - .4:
                    up = bit.translate([0, 0, .4])
                    add.append(bit)
                    if ((up - m) - bit).volume() < .05:            # there's ceiling above to bite into
                        add.append(up)
    if not add:
        return V, F
    m = m + m3.Manifold.batch_boolean(add, m3.OpType.Add)
    bits = m.decompose()
    if len(bits) > 1 and not any(b.volume() < -.05 for b in bits):  # sweep out invisible crumbs
        big = [b for b in bits if b.volume() > .05]
        m = m3.Manifold.batch_boolean(big, m3.OpType.Add) if len(big) > 1 else big[0]
    return _mesh_of(m)


def join_loose(V, F):
    """A LEGO part is one piece: any bit left floating by a hairline gap gets grown just enough to touch (v3.1)."""
    import manifold3d as m3
    m = _solid(V, F)
    bits = [b for b in m.decompose() if abs(b.volume()) > .05]
    if len(bits) < 2 or any(b.volume() < 0 for b in bits):
        return V, F
    bits.sort(key=lambda b: -b.volume())
    body, loose = bits[0], bits[1:]
    for gap in (.1, .2, .35, .5, .7):
        left = []
        for b in loose:
            for d in ((0, 0, 1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (.7, .7, 0), (-.7, .7, 0), (.7, -.7, 0),
                      (-.7, -.7, 0), (0, 0, -1)):
                g = b + b.translate([gap * q for q in d])
                if (g ^ body).volume() > .005 and g.bounding_box()[2] > -1e-3:
                    body = body + g
                    break
            else:
                left.append(b)
        loose = left
    out = m3.Manifold.batch_boolean([body] + loose, m3.OpType.Add)
    big = [b for b in out.decompose() if b.volume() > .05]
    out = m3.Manifold.batch_boolean(big, m3.OpType.Add) if len(big) > 1 else big[0]
    return _mesh_of(out)


def part_to_mesh(lib, number, stud_adjust=0.0, tube_adjust=0.0, fixed=True, whole_roof=True):
    fx = fixed_part(number) if fixed else None
    if fx:
        d = np.load(_fixed_path(fx))
        V, F = d["v"].astype(float), d["f"].astype(np.int64)
        if fx == "minifig_torso":
            try:
                V, F = fit_neck(V, F)
            except Exception:                              # no manifold3d: the saved torso has the standard neck
                pass
        return V, F, 0, []
    fl = Flattener(lib, stud_adjust, tube_adjust)
    tris = fl.flatten(number + ".dat")
    if len(tris) == 0:
        raise ValueError("part has no solid faces")
    # LDraw: y points down. Convert to mm, Z up (a proper rotation, so faces keep their direction)
    t = np.empty_like(tris)
    t[..., 0] = tris[..., 0]
    t[..., 1] = tris[..., 2]
    t[..., 2] = -tris[..., 1]
    t *= LDU
    verts, faces, open_edges = clean_mesh(t)
    verts = deepen_underside(verts, faces, whole_roof)
    # sit it on the bed, centred
    mn, mx = verts.min(axis=0), verts.max(axis=0)
    verts = verts - [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]]
    return verts, faces, open_edges, sorted(fl.missing)


def write_stl(path, verts, faces, title="BrickForge"):
    v0, v1, v2 = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    n = np.cross(v1 - v0, v2 - v0)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    ln[ln == 0] = 1
    n = n / ln
    rec = np.zeros(len(faces), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"] = n
    rec["v"] = np.stack([v0, v1, v2], axis=1)
    with open(path, "wb") as f:
        f.write(title.encode("ascii", "replace")[:80].ljust(80, b" "))
        f.write(struct.pack("<I", len(faces)))
        f.write(rec.tobytes())


PLATE_SIZE = (256.0, 256.0)   # mm - Dave's Bambu P2S (also X1/P1/A1)
PLATE_MARGIN = 6.0             # mm kept clear round the edge
PLATE_GAP = 4.0                # mm between pieces


def plate_layout(size_xy, copies, plate=PLATE_SIZE, gap=PLATE_GAP):
    """Grid positions (x, y of each copy's corner) for `copies` of one piece, centred on the plate."""
    w, d = float(size_xy[0]) + gap, float(size_xy[1]) + gap
    cols = max(1, min(copies, int((plate[0] - 2 * PLATE_MARGIN + gap) // w) or 1))
    sq = max(1, math.ceil(math.sqrt(copies * d / max(w, 1e-6))))
    cols = max(1, min(cols, sq))
    rows = math.ceil(copies / cols)
    gw, gd = cols * w - gap, rows * d - gap
    x0, y0 = (plate[0] - gw) / 2, (plate[1] - gd) / 2
    return [(x0 + (i % cols) * w, y0 + (i // cols) * d) for i in range(copies)]


def pack_plates(pieces, plate=PLATE_SIZE, gap=PLATE_GAP, margin=PLATE_MARGIN):
    """Pack pieces onto as few build plates as it takes.
    pieces: list of (key, (w, d)) - one entry per copy. Returns a list of plates, each a
    list of (key, x, y, rotated) - rotated pieces are turned 90 degrees to fit better.
    Simple shelf packing: biggest first, rows left to right, front to back."""
    W, D = plate[0] - 2 * margin, plate[1] - 2 * margin
    items = []
    for key, (w, d) in pieces:
        rot = w < d and d <= W           # lie long pieces along the rows
        if w > W and d <= W:
            rot = True
        items.append((key, (d, w) if rot else (w, d), rot))
    items.sort(key=lambda it: (-it[1][1], -it[1][0]))
    plates, cur = [], []
    x = y = shelf = 0.0
    for key, (w, d), rot in items:
        if x > 0 and x + w > W:                      # next row
            x, y, shelf = 0.0, y + shelf + gap, 0.0
        if cur and y + d > D:                        # plate full
            plates.append(cur)
            cur, x, y, shelf = [], 0.0, 0.0, 0.0
        cur.append((key, margin + x, margin + y, rot))
        x += w + gap
        shelf = max(shelf, d)
    if cur:
        plates.append(cur)
    # centre each plate's layout on the bed
    out = []
    for pl in plates:
        sizes = {k: s for k, s in pieces}
        maxx = max(px + (sizes[k][1] if r else sizes[k][0]) for k, px, py, r in pl)
        maxy = max(py + (sizes[k][0] if r else sizes[k][1]) for k, px, py, r in pl)
        dx = (plate[0] - (maxx - margin)) / 2 - margin
        dy = (plate[1] - (maxy - margin)) / 2 - margin
        out.append([(k, px + dx, py + dy, r) for k, px, py, r in pl])
    return out


def _esc(t):
    return t.replace("&", "and").replace("<", "").replace(">", "").replace('"', "")


def write_3mf(path, objects, placements, title="BrickForge"):
    """A 3MF build plate. objects: {key: (V, F, name)}; placements: [(key, x, y, rotated)].
    Each shape is stored once and placed as many times as needed (instances)."""
    import zipfile
    ids, res = {}, []
    for n, (key, (V, F, name)) in enumerate(objects.items(), 1):
        V = np.asarray(V, float)
        V = V - V.min(axis=0)
        ids[key] = (n, V.max(axis=0))
        vx = "".join(f'<vertex x="{a:.4f}" y="{b:.4f}" z="{c:.4f}"/>' for a, b, c in V)
        tr = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in np.asarray(F))
        res.append(f'<object id="{n}" type="model" name="{_esc(name)}"><mesh>'
                   f'<vertices>{vx}</vertices><triangles>{tr}</triangles></mesh></object>')
    items = []
    for key, x, y, rot in placements:
        oid, size = ids[key]
        if rot:   # turn 90 degrees, then shift so it still starts at x, y
            items.append(f'<item objectid="{oid}" transform="0 1 0 -1 0 0 0 0 1 {x + size[1]:.3f} {y:.3f} 0"/>')
        else:
            items.append(f'<item objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 {x:.3f} {y:.3f} 0"/>')
    model = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<metadata name="Title">{_esc(title)}</metadata>'
             f'<resources>{"".join(res)}</resources><build>{"".join(items)}</build></model>')
    ctypes = ('<?xml version="1.0" encoding="UTF-8"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
              '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)


def write_3mf_plate(path, verts, faces, copies, title="BrickForge"):
    """One piece `copies` times on a plate (more plates' worth just packs tighter - see pack_plates)."""
    V = np.asarray(verts, float)
    size = V.max(axis=0) - V.min(axis=0)
    spots = plate_layout(size[:2], copies)
    write_3mf(path, {"p": (V, faces, title)}, [("p", x, y, False) for x, y in spots], title)


def save_piece(folder, stem, verts, faces, copies, title, plates=True):
    """STL for a single piece; a ready-laid-out 3MF build plate when there are several."""
    if plates and copies > 1:
        path = os.path.join(folder, stem + f" x{copies}.3mf")
        write_3mf_plate(path, verts, faces, copies, title)
    else:
        path = os.path.join(folder, stem + ".stl")
        write_stl(path, verts, faces, title)
    return path


def safe_filename(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:120] or "part"


SEAL_MAX_FACES = 15000   # bigger parts skip our sealer (too slow) and go to Windows repair


def make_printable(verts, faces, open_edges, windows=True, exact=True):
    """Try to turn the part into one sealed solid.
    1. our own sealer (exact, great for bricks/plates/tiles)
    2. our own repair (remesh.py) - the same on Linux and Windows
    3. Windows' built-in 3D-print repair (what Bambu Studio's "Fix model" uses), if ours can't
    Returns (verts, faces, open_edges, how)."""
    if open_edges == 0:
        return verts, faces, 0, "already sealed"
    if exact and len(faces) <= SEAL_MAX_FACES:
        try:
            import ldraw_seal
            V2, F2, o2 = ldraw_seal.seal(verts, faces)
            if o2 == 0 and len(F2):
                return V2, F2, 0, "sealed"
        except Exception:
            pass
    if not windows:
        return verts, faces, open_edges, "not sealed"
    why = ""
    try:
        import remesh
        if remesh.available():
            V2, F2 = remesh.repair(verts, faces)
            return V2, F2, 0, "sealed (rebuilt)"
        why += "own repair not available: " + remesh.WHY
    except Exception as e:
        why += f"own repair failed: {e}"
    try:
        import winrepair
        if not winrepair.AVAILABLE:
            why += "; Windows repair not available: " + winrepair.why_unavailable()
        else:
            r = winrepair.repair(verts, faces)
            if r is not None and len(r[1]):
                V2, F2 = r
                _, _, o2 = clean_mesh(V2[F2])
                return V2, F2, o2, "sealed (Windows repair)" if o2 == 0 else "Windows repair (partly) - Bambu Studio will finish it"
            why += "; Windows repair failed: " + (winrepair.last_error() or "no reason given")
    except Exception as e:
        why += f"; Windows repair failed: {e}"
    return verts, faces, open_edges, "not sealed - Bambu Studio will offer to fix it" + (f" ({why})" if why else "")


def solid_part(lib, number, stud=0.0, tube=0.0, seal=True):
    """(verts, faces, open_edges, how, missing), sealed if at all possible."""
    V, F, o, miss = part_to_mesh(lib, number, stud, tube)
    if not seal:
        return V, F, o, "", miss
    r = make_printable(V, F, o, windows=False)
    if r[2]:                    # a few slopes only seal with their underside left the way LDraw joins it
        V1, F1, o1, _ = part_to_mesh(lib, number, stud, tube, whole_roof=False)
        r1 = make_printable(V1, F1, o1, windows=False)
        r = r1 if r1[2] == 0 else make_printable(V, F, o, exact=False)
    if HEADS.match(number.lower()):
        try:
            r = (*fit_head_hole(r[0], r[1]), 0, r[3])
        except Exception:
            pass
    fx = fixed_part(number)
    if r[2] == 0 and not fx and not minifig_piece(number) and not HEADS.match(number.lower()):
        for step in (stud_pockets, tube_posts, join_loose):
            try:
                r = (*step(r[0], r[1]), r[2], r[3])
            except Exception as e:                                 # say so - never skip it quietly
                r = (*r[:3], r[3] + f" - WARNING: {step.__name__} failed ({e}), may not fit")
        try:
            n = sum(b.volume() > .5 for b in _solid(r[0], r[1]).decompose()) - 1
            if n > 0:
                r = (*r[:3], r[3] + f" - CAREFUL: {n} loose bit(s) inside that may break off")
        except Exception:
            pass
    how = r[3] if not fx else FIXED_NOTES.get(fx, "sealed")
    return r[0], r[1], r[2], how, miss


def print_pieces(lib, number, stud=0.0, tube=0.0, seal=True, nosupport=True):
    """A part as it goes on the bed: [dict(key, V, F, name, how, open, missing, supports)] - two halves if it's cut."""
    V, F, o, how, miss = solid_part(lib, number, stud, tube, seal)
    name = lib.description(number).lstrip("~=_|")
    out, note, code = [(V, F, "")], "", ""
    if nosupport:
        import nosupport as ns
        r = ns.recipe(lib, number)
        if r:
            try:
                out, code = ns.place(V, F, r), r[0]
                note = ", " + ns.NOTE[code]
            except Exception as e:
                note = f", couldn't turn it ({e})"
    return [dict(key=number + label.replace(" - half ", " "), V=v, F=f, name=name + label, how=how + note, open=o, missing=miss,
                 supports=code == "s") for v, f, label in out]


def write_plates(folder, stem, objects, pieces, title, numbered=False):
    """Packs pieces [(key, (w, d))] onto as few build plates as it takes. Returns the files."""
    layout, paths = pack_plates(pieces), []
    for i, pl in enumerate(layout, 1):
        name = stem + (f" - plate {i} of {len(layout)}" if numbered or len(layout) > 1 else "")
        paths.append(os.path.join(folder, safe_filename(name) + ".3mf"))
        write_3mf(paths[-1], {k: objects[k] for k in {q[0] for q in pl}}, pl, f"{title} plate {i} of {len(layout)}")
    return paths


def assembly_pieces(lib, number, depth=0):
    """{part number: count} of the separate pieces in an assembly (minifig legs -> hips, left leg, right leg)."""
    number = lib.follow_moved(number)
    comps = lib.components(number) if depth < 5 else None
    if not comps or fixed_part(number):
        return {(minifig_piece(number) or (number,))[0] if depth else number: 1}
    out = {}
    for sub, _, n in comps:
        for p, k in assembly_pieces(lib, sub, depth + 1).items():
            out[p] = out.get(p, 0) + n * k
    return out


def _colour_head(lib, number, desc, out_dir, stud, tube, copies):
    """A printed minifig head as a multicolour Bambu Studio project, or None if it isn't one."""
    import heads
    if not heads.plain_head(number) or not heads.available():
        return None
    parts = heads.head_parts(lib, number, stud=stud, tube=tube)
    if not parts:
        return None
    os.makedirs(out_dir, exist_ok=True)
    clean = desc.lstrip("~=_|")
    path = os.path.join(out_dir, safe_filename(f"{number} - {clean}" + (f" x{copies}" if copies > 1 else "") + " - COLOUR") + ".3mf")
    used = heads.write_project(path, [(f"{number} {clean}", parts, copies)], clean)
    V = np.vstack([p[2] for p in parts])
    return {"ok": True, "number": number, "desc": desc, "path": path, "faces": sum(len(p[3]) for p in parts),
            "size": V.max(0) - V.min(0), "open_edges": 0, "missing": [], "pieces": None,
            "sealed": "in colour: " + ", ".join(f"{i} {n}" for i, (n, _) in enumerate(used, 1))}


def generate(lib, number, out_dir, stud_adjust=0.0, tube_adjust=0.0, seal=True, copies=1, plates=True, nosupport=True, faces=False):
    """Makes a part ready to print: an STL for a single piece, a laid-out 3MF build plate when there's more than one
    (copies, an assembly's separate pieces, two halves). plates=False: STLs only. Returns info for the log."""
    resolved, sugg = lib.resolve(number)
    if resolved is None:
        return {"ok": False, "number": number, "suggest": sugg}
    copies = max(1, int(copies))
    desc = lib.description(resolved)
    if faces:
        r = _colour_head(lib, resolved, desc, out_dir, stud_adjust, tube_adjust, copies)
        if r:
            return r
    parts = assembly_pieces(lib, resolved)
    if len(parts) == 1 and sum(parts.values()) == 1:
        parts = {resolved: 1}
    todo = [(q, n * copies) for p, n in parts.items() for q in print_pieces(lib, p, stud_adjust, tube_adjust, seal, nosupport)]
    clean = desc.lstrip("~=_|") if len(parts) == 1 else \
        lib.description(lib.follow_moved(resolved)).lstrip("~=_|").replace("(Obsolete)", "").strip()
    stem = f"{resolved} - {clean}"
    os.makedirs(out_dir, exist_ok=True)
    first = todo[0][0]
    if len(todo) == 1 and (copies == 1 or not plates):
        path = os.path.join(out_dir, safe_filename(stem + (" - NEEDS SUPPORTS" if first["supports"] else "")) + ".stl")
        write_stl(path, first["V"], first["F"], f"{resolved} {desc}")
    elif plates:
        for flag in (False, True):
            objects, spots = {}, []
            for q, n in todo:
                if q["supports"] == flag:
                    size = q["V"].max(0) - q["V"].min(0)
                    objects[q["key"]] = (q["V"], q["F"], q["key"] + " " + q["name"])
                    spots += [(q["key"], (float(size[0]), float(size[1])))] * n
            if spots:
                path = write_plates(out_dir, stem + (f" x{copies}" if copies > 1 else "") + (" - NEEDS SUPPORTS" if flag else ""),
                                    objects, spots, f"{resolved} {clean}")[0]
    else:
        path = os.path.join(out_dir, safe_filename(stem))
        os.makedirs(path, exist_ok=True)
        for q, n in todo:
            write_stl(os.path.join(path, safe_filename(f'{q["key"]} - {q["name"]}' + (f" - print {n}" if n > 1 else "")
                                                       + (" - NEEDS SUPPORTS" if q["supports"] else "")) + ".stl"), q["V"], q["F"], q["key"])
    worst = max(todo, key=lambda t: t[0]["open"])[0]
    return {"ok": True, "number": resolved, "desc": desc if len(parts) == 1 else clean, "path": path,
            "faces": sum(len(q["F"]) for q, _ in todo), "size": first["V"].max(0) - first["V"].min(0), "open_edges": worst["open"],
            "missing": sorted({m for q, _ in todo for m in q["missing"]}), "sealed": worst["how"],
            "pieces": [(q["key"], q["name"], n, q["how"]) for q, n in todo] if len(todo) > 1 else None}
