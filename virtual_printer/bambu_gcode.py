"""Read Bambu Studio G-code (.gcode or .gcode.3mf): layers, features, line widths, arcs, objects."""
import io, json, math, re, zipfile

# Bambu feature names -> the names the virtual printer uses
FEATURES = {
    "Outer wall": "External perimeter", "Inner wall": "Perimeter", "Overhang wall": "Overhang perimeter",
    "Bridge": "Bridge infill", "Internal Bridge": "Bridge infill", "Gap infill": "Gap fill",
    "Sparse infill": "Internal infill", "Internal solid infill": "Solid infill",
    "Top surface": "Top solid infill", "Bottom surface": "Solid infill",
    "Floating vertical shell": "Perimeter", "Ironing": "Ironing",
    "Support": "Support material", "Support interface": "Support material interface",
    "Support transition": "Support material", "Brim": "Brim", "Skirt": "Skirt",
    "Prime tower": "Wipe tower", "Custom": "Custom",
}
SKIP = {"Custom", "Wipe tower", "Skirt", "Brim"}     # not part of any object
NUM = re.compile(r"([XYZEFIJRP])(-?\d*\.?\d+)")


def load(path):
    """returns gcode text, plate info (dict or None), project settings (dict or None)"""
    if path.endswith(".3mf"):
        z = zipfile.ZipFile(path)
        names = z.namelist()
        g = [n for n in names if re.match(r"Metadata/plate_\d+\.gcode$", n)][0]
        text = z.read(g).decode("utf-8", "replace")
        plate = json.loads(z.read(g.replace(".gcode", ".json"))) if g.replace(".gcode", ".json") in names else None
        sett = json.loads(z.read("Metadata/project_settings.config")) if "Metadata/project_settings.config" in names else None
        return text, plate, sett
    return open(path).read(), None, None


def parse(text, arc_step_deg=6.0, default_obj=None):
    """layers: list of [z, h, segs]; each seg (x0,y0,x1,y1,w,type,obj)"""
    layers = []
    cur = None
    x = y = 0.0
    z = 0.0
    h = 0.2
    w = 0.42
    typ = ""
    obj = default_obj
    info = {}
    for line in io.StringIO(text):
        if line.startswith(";"):
            s = line[1:].strip()
            if s.startswith("Z_HEIGHT:"):
                z = float(s.split(":")[1])
                cur = [z, h, []]
                layers.append(cur)
            elif s.startswith("LAYER_HEIGHT:"):
                h = float(s.split(":")[1])
                if cur is not None:
                    cur[1] = h
            elif s.startswith("LINE_WIDTH:"):
                w = float(s.split(":")[1])
            elif s.startswith("FEATURE:"):
                typ = FEATURES.get(s.split(":", 1)[1].strip(), s.split(":", 1)[1].strip())
            elif s.startswith("start printing object, unique label id:") or s.startswith("OBJECT_ID:"):
                obj = int(s.rsplit(":", 1)[1])
            elif s.startswith("stop printing object"):
                obj = default_obj
            elif s.startswith("model printing time:"):
                info["time"] = s.split(":", 1)[1].split(";")[0].strip()
            elif s.startswith("total filament weight [g]"):
                info["grams"] = float(s.split(":")[1])
            continue
        c = line.split(";", 1)[0].strip()
        if not c or c[0] != "G":
            continue
        op = c.split()[0]
        if op not in ("G0", "G1", "G2", "G3"):
            continue
        v = dict(NUM.findall(c))
        nx = float(v["X"]) if "X" in v else x
        ny = float(v["Y"]) if "Y" in v else y
        e = float(v.get("E", 0))
        extruding = e > 0 and cur is not None and obj is not None and typ not in SKIP
        if op in ("G2", "G3") and ("I" in v or "J" in v):
            cx, cy = x + float(v.get("I", 0)), y + float(v.get("J", 0))
            a0 = math.atan2(y - cy, x - cx)
            a1 = math.atan2(ny - cy, nx - cx)
            r = math.hypot(x - cx, y - cy)
            if op == "G3":          # counter-clockwise
                while a1 <= a0:
                    a1 += 2 * math.pi
            else:
                while a1 >= a0:
                    a1 -= 2 * math.pi
            if extruding and r > 0:
                n = max(2, int(abs(a1 - a0) / math.radians(arc_step_deg)) + 1)
                px, py = x, y
                for k in range(1, n + 1):
                    a = a0 + (a1 - a0) * k / n
                    qx, qy = (nx, ny) if k == n else (cx + r * math.cos(a), cy + r * math.sin(a))
                    cur[2].append((px, py, qx, qy, w, typ, obj))
                    px, py = qx, qy
        elif extruding and (nx != x or ny != y):
            cur[2].append((x, y, nx, ny, w, typ, obj))
        x, y = nx, ny
    layers = [L for L in layers if L[2]]
    return layers, info
