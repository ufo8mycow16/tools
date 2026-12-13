"""Render a cutscene scene's shots (and a plan of the room) in Blender, exactly as the game stages them.
    python3 shotjob.py PAGE SCENE [--plan] [--only name,name] [--cutscenes other.json]
Writes ~/Documents/LotC_WoW/direct/<page>_<scene>/ : one PNG per shot (letterboxed like the game, name in the corner),
plan.png (cast labelled), and sheet.jpg with them all.
"""
import sys, json, os, subprocess, math
from PIL import Image, ImageDraw, ImageFont

GAME = "/run/media/glend/40D01413D0141230/Users/Glen/Documents/Third Moon/Lord of the Clans"
HERE = os.path.dirname(os.path.abspath(__file__))
CHAR_SCALE = 1.70 / 1.80
BAR = 0.09

args = sys.argv[1:]
page, scene_i = args[0], int(args[1])
want_plan = "--plan" in args
only = None
if "--only" in args:
    only = set(args[args.index("--only") + 1].split(","))
cpath = os.path.join(GAME, "episodes/lotc/data/cutscenes.json")
if "--cutscenes" in args:
    cpath = args[args.index("--cutscenes") + 1]


def res(p):
    return p if p.startswith("/") else p.replace("res://", GAME + "/")


cuts = json.load(open(cpath))
sets = json.load(open(os.path.join(GAME, "episodes/lotc/data/sets.json")))
cast = json.load(open(os.path.join(GAME, "data/cast.json")))
sc = cuts["pages"][page]["scenes"][scene_i]
room = sc.get("room", "")
if room == "prev":
    room = sc.get("_preview_room", "r001")
info = dict(sets[room])
if os.environ.get("SJ_MODEL"):
    info["model"] = os.environ["SJ_MODEL"]; info["stage"] = json.loads(os.environ["SJ_STAGE"]); info["yaw"] = float(os.environ["SJ_YAW"])
s = float(info.get("scale", sets.get("_set_scale", 1.0)))
yaw = float(sc.get("yaw", info.get("yaw", 0.0)))
st = sc.get("stage", info.get("stage", [0, 0, 0]))
# offset = -(stage * scale) rotated by yaw about Godot Y
a = math.radians(yaw)
x, y, z = st[0] * s, st[1] * s, st[2] * s
rx, rz = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
offset = [-rx, -y, -rz]


def body(key):
    e = cast.get(key, {})
    if "body" in e:
        return body(e["body"])
    return res(e.get("model", "")), float(e.get("scale", 1.0))


figs = []
for row in sc.get("cast", []):
    glb, sca = body(row[0])
    if not glb or not os.path.exists(glb):
        print("no body for", row[0]); continue
    look = [row[3], row[4]] if len(row) >= 5 else [row[1], row[2] + 3.0]
    f = {"name": row[0], "glb": glb, "pos": [row[1], row[2]], "look": look, "scale": CHAR_SCALE * sca}
    if len(row) >= 6: f["y"] = row[5]
    figs.append(f)
th = sc.get("thrall")
if isinstance(th, list):
    glb, sca = body("thrall")
    figs.append({"name": "hero", "glb": glb, "pos": [th[0], th[1]], "look": [th[2], th[3]], "scale": CHAR_SCALE * sca})

# where everyone is when each shot is first used (walks and turns played through the beats)
state = {f["name"]: [f["pos"][0], f["pos"][1], f["look"][0], f["look"][1]] for f in figs}
first_state = {}
def _use(name):
    if isinstance(name, str) and name not in first_state:
        first_state[name] = {k: list(v) for k, v in state.items()}
def _lookto(k, x, z):
    if k in state: state[k][2], state[k][3] = x, z
for b in sc.get("beats", []):
    if not b: continue
    t = b[0]
    if t == "cam": _use(b[1])
    elif t == "say" and len(b) >= 4: _use(b[3])
    elif t == "narrate" and len(b) >= 3: _use(b[2])
    elif t in ("walk", "walk_") and b[1] in state:
        k = b[1]; ox, oz = state[k][0], state[k][1]
        state[k][0], state[k][1] = float(b[2]), float(b[3])
        state[k][2], state[k][3] = float(b[2]) + (float(b[2]) - ox), float(b[3]) + (float(b[3]) - oz)
    elif t == "turn": _lookto(b[1], float(b[2]), float(b[3]))
    elif t == "face" and b[2] in state: _lookto(b[1], state[b[2]][0], state[b[2]][1])

shots = []
if "--look" in args:
    # eight views at eye height from a point: --look x,z[,y]
    v = [float(t) for t in args[args.index("--look") + 1].split(",")]
    lx, lz = v[0], v[1]; ly = v[2] if len(v) > 2 else 1.7
    for k in range(8):
        a2 = math.radians(k * 45.0)
        shots.append({"name": "look%03d" % (k * 45), "pos": [lx, ly, lz], "look": [lx + math.sin(a2), ly - 0.1, lz + math.cos(a2)], "fov": 60})
for name, sh in (sc.get("shots") or {}).items():
    if only and name not in only:
        continue
    d = dict(sh); d["name"] = name
    if name in first_state:
        d["figs"] = first_state[name]
    shots.append(d)

out = os.path.join(HERE, "direct", "%s_%d" % (page, scene_i))
os.makedirs(out, exist_ok=True)
job = {"set": {"glb": res(info["model"]), "scale": s, "yaw": yaw, "offset": offset,
               "objects": [{"glb": res(o["model"]), "pos": o["pos"], "yaw": o.get("yaw", 0)} for o in info.get("objects", [])]}, "figures": figs, "shots": shots,
       "plan": {"half": float(args[args.index("--half") + 1]) if "--half" in args else float(sc.get("_plan_half", 9.0)),
                "cut": float(args[args.index("--cut") + 1]) if "--cut" in args else float(sc.get("_plan_cut", 3.0))} if want_plan else None,
       "out": out, "width": 960, "height": 540, "outdoor": bool(info.get("outdoor", False))}
jp = os.path.join(out, "job.json")
json.dump(job, open(jp, "w"), indent=1)
r = subprocess.run(["blender", "-b", "--python", os.path.join(HERE, "shotview.py"), "--", jp], capture_output=True, text=True)
for line in r.stdout.splitlines():
    if line.startswith("FIG") or "Error" in line or "Traceback" in line:
        print(line)
if r.returncode:
    print(r.stdout[-3000:], r.stderr[-3000:])

try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
except Exception:
    font = ImageFont.load_default()
tiles = []
for sh in shots:
    p = os.path.join(out, sh["name"] + ".png")
    if not os.path.exists(p):
        continue
    im = Image.open(p).convert("RGB")
    d = ImageDraw.Draw(im)
    h = int(im.height * BAR)
    d.rectangle([0, 0, im.width, h], fill=(0, 0, 0)); d.rectangle([0, im.height - h, im.width, im.height], fill=(0, 0, 0))
    d.text((8, 6), sh["name"], fill=(255, 220, 0), font=font)
    im.save(p)
    tiles.append(im)
if want_plan and os.path.exists(os.path.join(out, "plan.png")):
    im = Image.open(os.path.join(out, "plan.png")).convert("RGB")
    d = ImageDraw.Draw(im)
    half = job["plan"]["half"]
    px = lambda gx, gz: ((gx + half) / (2 * half) * im.width, (gz + half) / (2 * half) * im.height)
    step = 1 if half <= 12 else 5
    for g in range(-int(half) // step * step, int(half) + 1, step):
        X, _ = px(g, 0); _, Y = px(0, g)
        d.line([X, 0, X, im.height], fill=(60, 60, 60) if g else (200, 0, 0)); d.line([0, Y, im.width, Y], fill=(60, 60, 60) if g else (200, 0, 0))
        d.text((X + 2, 2), str(g), fill=(255, 255, 255), font=font); d.text((2, Y + 2), str(g), fill=(255, 255, 255), font=font)
    for f in figs:
        X, Y = px(*f["pos"]); LX, LY = px(*f["look"])
        d.ellipse([X - 6, Y - 6, X + 6, Y + 6], outline=(0, 255, 0), width=3)
        d.line([X, Y, X + (LX - X) * 0.3, Y + (LY - Y) * 0.3], fill=(0, 255, 0), width=3)
        d.text((X + 8, Y - 8), f["name"], fill=(0, 255, 0), font=font)
    for sh in shots:
        if "pos" in sh:
            X, Y = px(sh["pos"][0], sh["pos"][2]); LX, LY = px(sh["look"][0], sh["look"][2])
            d.rectangle([X - 5, Y - 5, X + 5, Y + 5], outline=(255, 220, 0), width=2)
            d.line([X, Y, LX, LY], fill=(255, 220, 0), width=1)
            d.text((X + 6, Y + 4), sh["name"], fill=(255, 220, 0), font=font)
    im.save(os.path.join(out, "plan.png"))
if tiles:
    W, H = 480, 270
    cols = 3
    sheet = Image.new("RGB", (W * cols, H * ((len(tiles) + cols - 1) // cols)))
    for i, t in enumerate(tiles):
        sheet.paste(t.resize((W, H)), ((i % cols) * W, (i // cols) * H))
    sheet.save(os.path.join(out, "sheet.jpg"), quality=85)
print("OUT", out)
