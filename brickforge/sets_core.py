"""BrickForge sets: browse LEGO sets (Rebrickable catalogue, built into sets.db by
make_sets.py) and generate every printable piece of a set, sorted into colour folders."""
import os, re, sqlite3
from collections import defaultdict

import ldraw_core as core


class SetsDB:
    def __init__(self, path, lib=None):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lib = lib

    def themes(self):
        rows = self.db.execute("SELECT theme, COUNT(*) FROM sets GROUP BY theme").fetchall()
        tops = defaultdict(int)
        for t, n in rows:
            tops[t.split(" > ")[0]] += n
        return sorted(tops.items(), key=lambda x: x[0].lower())

    def search(self, text="", theme=None, limit=3000):
        q = "SELECT set_num, name, year, theme, num_parts FROM sets WHERE 1=1"
        args = []
        for w in text.split():
            q += " AND (set_num LIKE ? OR name LIKE ? OR theme LIKE ?)"
            args += [w + "%" if w[:1].isdigit() else f"%{w}%", f"%{w}%", f"%{w}%"]
        if theme:
            q += " AND (theme = ? OR theme LIKE ?)"
            args += [theme, theme + " > %"]
        q += " ORDER BY year, set_num LIMIT ?"
        args.append(limit)
        rows = self.db.execute(q, args).fetchall()
        # exact set number first ("171" -> 171-1)
        t = text.strip().lower()
        if t:
            rows.sort(key=lambda r: (r[0].lower().split("-")[0] != t and r[0].lower() != t,))
        return rows

    def info(self, set_num):
        return self.db.execute("SELECT set_num, name, year, theme, num_parts FROM sets WHERE set_num=?",
                               (set_num,)).fetchone()

    def picture_url(self, set_num):
        try:
            r = self.db.execute("SELECT img_url FROM sets WHERE set_num=?", (set_num,)).fetchone()
            return r[0] if r and r[0] else None
        except sqlite3.OperationalError:       # catalogue built before pictures were added
            return None

    def contents(self, set_num, spares=False, minifigs=True):
        """List of dicts, one per part+colour."""
        q = """SELECT sp.rb_part, p.ld_part, p.name, sp.color_id, c.name, c.rgb, c.trans,
                      SUM(sp.qty), sp.source
               FROM set_parts sp JOIN parts p ON p.rb_part = sp.rb_part
               JOIN colors c ON c.id = sp.color_id
               WHERE sp.set_num = ?"""
        if not spares:
            q += " AND sp.spare = 0"
        if not minifigs:
            q += " AND sp.source != 'minifig'"
        q += " GROUP BY sp.rb_part, sp.color_id ORDER BY c.name, p.name"
        out = []
        for rb, ld, name, cid, cname, rgb, trans, qty, src in self.db.execute(q, (set_num,)):
            out.append(dict(rb=rb, ld=ld, name=name, color_id=cid, color=cname, rgb=rgb,
                            trans=bool(trans), qty=int(qty), source=src))
        if self.lib is not None:
            out = self._explode(out)
        return out

    def _colour(self, ld_colour, fallback):
        try:
            r = self.db.execute("SELECT c.id, c.name, c.rgb, c.trans FROM ld_colors l JOIN colors c "
                                "ON c.id = l.color_id WHERE l.ld_id = ?", (ld_colour,)).fetchone()
        except sqlite3.OperationalError:
            r = None
        return r if r else fallback

    def _explode(self, rows):
        """Break 'complete assembly' parts into the separate pieces you'd actually print."""
        lib = self.lib
        result = []
        by_name = {n.lower(): (i, n, rgb, t) for i, n, rgb, t in
                   self.db.execute("SELECT id, name, rgb, trans FROM colors")}

        def named(text):
            """The colour whose name `text` ends with ("..., Dark Blue" -> Dark Blue)."""
            w = text.lower().replace(",", " , ").replace("/", " / ").split()
            for i in range(max(0, len(w) - 4), len(w)):
                c = by_name.get(" ".join(w[i:]))
                if c:
                    return c
            return None

        def limb_colours(name):
            """Legs, arms and hands often aren't the colour of the hips/torso - the catalogue only
            says so in the name ("Hips and Blue Legs", "Torso ..., White Arms, Yellow Hands")."""
            out = {}
            m = re.match(r"Hips (?:and|with) (.+?)(?: Medium| Long| Short)? Legs\b", name)
            if m:
                out["leg"] = named(m.group(1))
            m = re.findall(r"([^,]+?) Arms( and Hands)?\b", name)
            if m:
                out["arm"] = named(m[-1][0])
                if m[-1][1]:
                    out["hand"] = out["arm"]
            m = re.findall(r"([^,]+?) Hands\b", name)
            if m and "hand" not in out:
                out["hand"] = named(m[-1])
            return {k: v for k, v in out.items() if v}

        def add(part, qty, colour, parent_name, src, depth, limbs=None):
            fig = core.minifig_piece(part)
            if fig:                              # every print/mould of a minifig piece is one shape
                part = fig[0]
                colour = (limbs or {}).get(fig[1].split("_")[1], colour)
            comps = lib.components(part) if depth < 4 else None
            if not comps:
                desc = lib.description(part).lstrip("~=_|")
                result.append(dict(rb=part, ld=part, name=desc, color_id=colour[0], color=colour[1],
                                   rgb=colour[2], trans=bool(colour[3]), qty=qty, source=src,
                                   from_assembly=parent_name))
                return
            for sub, ldc, n in comps:
                col = colour if ldc == 16 else self._colour(ldc, colour)
                add(sub, qty * n, col, parent_name, src, depth + 1, limbs)

        for r in rows:
            # 970cNN is "legs in colour NN" in the catalogue but "legs with pattern NN" in LDraw - 970c36
            # (bright green legs) came out with a wooden leg. Go by what it is, not the number.
            if re.match(r"970c\d", r["rb"]) and re.match(r"Hips (and|with) [\w\- ]+? Legs\b", r["name"]) \
                    and not re.search(r"\b(Medium|Long|Short|Left|Right|Wood\w*|Peg)\b", r["name"].split(" Legs")[0]):
                r = dict(r, ld="73200b")
            if r["ld"] and lib.components(r["ld"]):
                add(r["ld"], r["qty"], (r["color_id"], r["color"], r["rgb"], r["trans"]), r["name"], r["source"], 0,
                    limb_colours(r["name"]))
            else:
                result.append(r)
        # merge identical piece+colour lines
        merged = {}
        for r in result:
            k = (r["ld"] or r["rb"], r["color_id"])
            if k in merged:
                merged[k]["qty"] += r["qty"]
            else:
                merged[k] = dict(r)
        return sorted(merged.values(), key=lambda r: (r["color"], r["name"]))


def fetch_picture(url, cache_dir):
    """Download a set picture once and keep it; returns the local file path or None."""
    import urllib.request
    os.makedirs(cache_dir, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9._-]", "_", url.rsplit("/", 1)[-1]) or "picture.jpg"
    path = os.path.join(cache_dir, name)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    req = urllib.request.Request(url, headers={"User-Agent": "BrickForge/1.4 (personal set viewer)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = r.read()
    with open(path, "wb") as f:
        f.write(data)
    return path


LEGO_SITE_FROM = 2002   # LEGO's own instructions site only reliably covers sets from about here on


def instructions_links(set_num, year=None, name=""):
    """Places that have building instructions for a set, best first for its age.
    LEGO.com only has newer sets; older ones live as scans on Peeron, Brickset,
    Rebrickable (links to scans other people upload) or wherever a web search finds them."""
    from urllib.parse import quote_plus
    base = set_num.split("-")[0]
    lego = ("LEGO.com (sets from about 2002 on)",
            "https://www.lego.com/service/buildinginstructions/" + base)
    peeron = ("Peeron - scanned instructions for older sets", f"http://www.peeron.com/scans/{set_num}/")
    brickset = ("Brickset", f"https://brickset.com/sets/{set_num}")
    rebrick = ("Rebrickable", f"https://rebrickable.com/sets/{set_num}/")
    search = ("Search the web", "https://www.google.com/search?q="
              + quote_plus(f"LEGO {base} {name} instructions".strip()))
    old = year is not None and int(year) < LEGO_SITE_FROM
    return [peeron, brickset, rebrick, search, lego] if old else [lego, brickset, rebrick, peeron, search]


def instructions_url(set_num, year=None, name=""):
    return instructions_links(set_num, year, name)[0][1]


METAL = ("steel", "metal", "magnet cylindrical", "magnet  ", "bulb", "lamp")


def unprintable_reason(row):
    n = row["name"].lower()
    if row["ld"] and any(w in n for w in METAL) and "holder" not in n:
        return "metal / magnet - use the real thing"
    if row["ld"] is None:
        if "sticker" in n:
            return "sticker sheet"
        return "no 3D shape for this part in the LDraw library"
    for w in ("string", "rubber", "hose", "chain", "cloth", "fabric", "electric", "motor", "battery"):
        if w in n:
            return "printable, but the real one is " + ("flexible" if w in ("string", "rubber", "hose", "chain", "cloth", "fabric") else "electrical")
    return ""


def generate_set(lib, sdb, set_num, out_dir, stud=0.0, tube=0.0, spares=False, minifigs=True,
                 seal=True, log=print, progress=None, cancel=None, plates=True, nosupport=True, faces=False):
    info = sdb.info(set_num)
    rows = sdb.contents(set_num, spares, minifigs)
    folder = os.path.join(out_dir, core.safe_filename(f"{set_num} - {info[1]}"))
    os.makedirs(folder, exist_ok=True)
    # group by LDraw shape + colour (two catalogue numbers can share one shape)
    groups = defaultdict(lambda: dict(qty=0, names=set(), rbs=set()))
    skipped, colour_heads, blank = [], {}, []
    if faces:
        import heads
        faces = heads.available()
        if not faces:
            log("Faces can't be done in colour here: " + heads.WHY)
    for r in rows:
        if faces and (heads.is_printed_head(r["rb"]) or heads.plain_head(r["ld"] or "")):
            face = heads.face_for(r["rb"], r["ld"])
            if face and lib.has_part(face + ".dat"):
                k = (face, r["color"])
                if k in colour_heads:
                    colour_heads[k]["qty"] += r["qty"]
                else:
                    colour_heads[k] = dict(r)
                continue
            blank.append(r)
        if r["ld"] is None or unprintable_reason(r).startswith("metal"):
            skipped.append(r)
            continue
        g = groups[(lib.follow_moved(r["ld"]), r["color"])]
        g["qty"] += r["qty"]
        g["names"].add(r["name"])
        g["rbs"].add(r["rb"])
    head_plates, head_lines = [], []
    for (face, colour), r in colour_heads.items():
        try:
            parts = heads.head_parts(lib, face, (colour, "#" + r["rgb"]), stud, tube)
        except Exception as e:
            log(f"  {face}: couldn't do the face in colour - {e}")
            parts = None
        if parts:
            head_plates.append((f"{face} {r['name']}", parts, r["qty"]))
        else:                                    # print it plain rather than leave it out
            blank.append(r)
            g = groups[(lib.follow_moved(r["ld"] or face), colour)]
            g["qty"] += r["qty"]; g["names"].add(r["name"]); g["rbs"].add(r["rb"])
    shapes = sorted({ld for ld, _ in groups})
    meshes = {}
    done = 0
    log(f"{set_num} {info[1]}: {len(shapes)} different shapes, {len(groups)} shape/colour combinations")
    for i, ld in enumerate(shapes):
        if cancel and cancel():
            log("Stopped.")
            break
        if progress:
            progress(i, len(shapes))
        try:
            meshes[ld] = core.print_pieces(lib, ld, stud, tube, seal, nosupport)
        except Exception as e:
            log(f"  {ld}: failed - {e}")
    lines = []
    by_colour = defaultdict(list)
    for (ld, colour), g in sorted(groups.items(), key=lambda x: (x[0][1], x[0][0])):
        if ld not in meshes:
            continue
        desc = lib.description(ld).lstrip("~=_|")
        cdir = os.path.join(folder, core.safe_filename(colour))
        os.makedirs(cdir, exist_ok=True)
        # one spool at a time (Dave's P2S has no AMS): every piece of this colour goes onto
        # ready-packed build plates; each shape also saved on its own for reprints
        sdir = os.path.join(cdir, "single pieces") if plates else cdir
        os.makedirs(sdir, exist_ok=True)
        for p in meshes[ld]:
            name = f'{p["key"]} - {p["name"]}' + ("" if plates else f" - print {g['qty']}") + (" - NEEDS SUPPORTS" if p["supports"] else "")
            core.write_stl(os.path.join(sdir, core.safe_filename(name) + ".stl"), p["V"], p["F"], p["key"] + " " + desc)
            # string, chain and the like come as hundreds of little segments - they get a
            # single-piece file but stay off the plates (use real string)
            if plates and not any(w in desc.lower() for w in ("string", "chain", "hose", "cable")):
                by_colour[colour].append((p, g["qty"]))
        done += g["qty"]
        lines.append(f"  {g['qty']:4d} x  {colour:<22} {ld:<12} {desc}   [{meshes[ld][0]['how']}]")
    plate_lines = []
    for colour, parts in by_colour.items():
        cdir = os.path.join(folder, core.safe_filename(colour))
        for flag in (False, True):              # pieces that need supports get plates of their own
            objects, pieces = {}, []
            for p, qty in parts:
                if p["supports"] == flag:
                    size = p["V"].max(axis=0) - p["V"].min(axis=0)
                    objects[p["key"]] = (p["V"], p["F"], p["key"] + " " + p["name"])
                    pieces += [(p["key"], (float(size[0]), float(size[1])))] * qty
            if pieces:
                label = colour + (" - NEEDS SUPPORTS" if flag else "")
                n = len(core.write_plates(cdir, label, objects, pieces, f"{set_num} {label}", numbered=True))
                plate_lines.append(f"  {label:<40} {n} plate(s), {len(pieces)} pieces")
    if head_plates:
        hdir = os.path.join(folder, "Heads in colour")
        os.makedirs(hdir, exist_ok=True)
        sheets = heads.plates(head_plates)
        for i, sheet in enumerate(sheets, 1):
            used = heads.write_project(os.path.join(hdir, f"Heads in colour - plate {i} of {len(sheets)}.3mf"), sheet, f"{set_num} heads")
            n = sum(h[2] for h in sheet)
            done += n
            head_lines.append(f"  Plate {i} of {len(sheets)}: {n} head(s) - filaments " + ", ".join(f"{k} = {c}" for k, (c, _) in enumerate(used, 1)))
            head_lines += [f"    {q:4d} x  {name}" for name, _, q in sheet]
        log(f"{sum(h[2] for h in head_plates)} heads with their faces in colour, on {len(sheets)} plate(s) in 'Heads in colour'")
    if progress:
        progress(len(shapes), len(shapes))
    # parts list
    with open(os.path.join(folder, "Parts list.txt"), "w", encoding="utf-8") as f:
        f.write(f"{set_num}  {info[1]}  ({info[2]}, {info[3]})\n")
        f.write("Building instructions:\n")
        for label, url in instructions_links(set_num, info[2], info[1]):
            f.write(f"  {label}: {url}\n")
        f.write("\n")
        if plate_lines:
            f.write("BUILD PLATES (one colour at a time - open a plate in Bambu Studio and print):\n")
            f.write("\n".join(plate_lines) + "\n\n")
        if head_lines:
            f.write("HEADS IN COLOUR (several filaments - use the AMS; each colour is already on its own filament):\n")
            f.write("\n".join(head_lines) + "\n\n")
        if blank:
            f.write("HEADS WITH NO FACE - the parts library doesn't have these faces drawn, so they print blank:\n")
            f.write("\n".join(f"  {r['qty']:4d} x  {r['color']:<22} {r['name']}" for r in blank) + "\n\n")
        f.write(f"PRINTED - {done} pieces, sorted into a folder per colour:\n")
        f.write("\n".join(lines) + "\n")
        warn = [r for r in rows if r["ld"] and unprintable_reason(r) and not unprintable_reason(r).startswith("metal")]
        if warn:
            f.write("\nPRINTED, BUT CHECK THESE:\n")
            for r in warn:
                f.write(f"  {r['qty']:4d} x  {r['color']:<22} {r['name']}  - {unprintable_reason(r)}\n")
        if skipped:
            f.write("\nNOT PRINTED:\n")
            for r in skipped:
                f.write(f"  {r['qty']:4d} x  {r['color']:<22} {r['name']}  - {unprintable_reason(r)}\n")
    log(f"Done - {done} pieces in {len(groups)} files, sorted by colour, in {folder}")
    if blank:
        log("Blank heads, because the library doesn't have these faces: " + ", ".join(f"{r['qty']} x {r['name']}" for r in blank))
    if skipped:
        log("Not printed: " + ", ".join(f"{r['qty']} x {r['name']}" for r in skipped))
    return folder
