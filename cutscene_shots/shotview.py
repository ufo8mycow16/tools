"""Cutscene shot preview: a WoW set placed exactly as the game places it, the cast standing where cutscenes.json puts
them (put down on the set's ground the way LotcRoom.settle does), rendered from given camera shots - so shots can be
chosen without running the game.

    blender -b --python shotview.py -- job.json

job.json:
  {"set": {"glb": path, "scale": s, "yaw": deg, "offset": [x,y,z]},          (Godot numbers, as SetRoom uses them)
   "figures": [{"glb": path, "pos": [x,z], "look": [x,z], "scale": s, "name": "rend"}],
   "shots": [{"name": "wide", "pos": [x,y,z], "look": [x,y,z], "fov": 40}],   (fov = vertical, like Godot)
            or built on someone, exactly as Cutscene.gd does it: {"name", "on": key|[k1,k2], "from", "dist", "h",
            "look_h", "over", "side", "back", "wide", "fov"}
   "plan": {"half": 9.0, "cut": 3.0} or null,                                 (a top-down view, ceiling cut off)
   "out": folder, "width": 960, "height": 540, "outdoor": false}
Prints "FIG name x y z" for where each figure ended up, and writes <out>/<shot name>.png.
"""
import bpy, sys, json, math, os
from mathutils import Vector

job = json.load(open(sys.argv[sys.argv.index("--") + 1]))
os.makedirs(job["out"], exist_ok=True)


def gv(x, y, z):
    """A Godot point in Blender space."""
    return Vector((x, -z, y))


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def import_glb(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    tops = [o for o in new if o.parent is None or o.parent not in new]
    root = bpy.data.objects.new("root", None)
    scene.collection.objects.link(root)
    for o in tops:
        o.parent = root
    return root, new


# ---- the set
s = job["set"]
set_root, set_objs = import_glb(s["glb"])
set_root.scale = (s["scale"],) * 3
set_root.rotation_euler = (0.0, 0.0, math.radians(s["yaw"]))
ox, oy, oz = s["offset"]
set_root.location = gv(ox, oy, oz)
bpy.context.view_layer.update()

depsgraph = bpy.context.evaluated_depsgraph_get()


def ground(x, z):
    """Like LotcRoom.settle: down from 2.5 m (under a roof), then from 10 m; None when nothing within 7 m."""
    for top in (2.5, 10.0):
        hit, loc, *_ = scene.ray_cast(depsgraph, gv(x, top, z), Vector((0, 0, -1)), distance=top + 8.0)
        if hit:
            y = loc.z
            return y if abs(y) < 7.0 else None
    return None


# ---- the cast
FIGS = {}      # key -> (root, objs)
BASE = {}
for f in job.get("figures", []):
    root, objs = import_glb(f["glb"])
    x, z = f["pos"]
    y = f["y"] if "y" in f else ground(x, z)
    y = 0.0 if y is None else y
    root.location = gv(x, y, z)
    lx, lz = f.get("look", [x, z + 1.0])
    dx, dz = lx - x, lz - z
    root.rotation_euler = (0.0, 0.0, math.atan2(dx, dz)) if (dx or dz) else (0, 0, 0)
    root.scale = (f.get("scale", 1.0),) * 3
    FIGS[f.get("name", "?")] = (root, objs)
    BASE[f.get("name", "?")] = (x, z)
    print("FIG %s %.2f %.2f %.2f" % (f.get("name", "?"), x, y, z))

# ---- light: a warm key, a cool fill, some sky
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.35, 0.4, 0.5, 1) if job.get("outdoor") else (0.18, 0.16, 0.14, 1)
bg.inputs[1].default_value = 1.0
for rot, energy, col in (((50, 0, 30), 3.5, (1.0, 0.88, 0.75)), ((60, 0, 210), 1.2, (0.7, 0.8, 1.0))):
    ld = bpy.data.lights.new("sun", "SUN")
    ld.energy = energy
    ld.color = col
    lo = bpy.data.objects.new("sun", ld)
    lo.rotation_euler = tuple(math.radians(a) for a in rot)
    scene.collection.objects.link(lo)
if not job.get("outdoor"):
    for p in ((0, 3.2, 0), (-4.8, 3.0, -1), (4.8, 3.0, -1)):    # Cutscene.build_room's lamps
        ld = bpy.data.lights.new("lamp", "POINT")
        ld.energy = 900
        ld.color = (1.0, 0.75, 0.5)
        lo = bpy.data.objects.new("lamp", ld)
        lo.location = gv(*p)
        scene.collection.objects.link(lo)

for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
    try:
        scene.render.engine = eng
        break
    except TypeError:
        pass
scene.render.resolution_x = job.get("width", 960)
scene.render.resolution_y = job.get("height", 540)
scene.render.image_settings.file_format = "PNG"
try:
    scene.view_settings.view_transform = "Standard"
except Exception:
    pass

cam_data = bpy.data.cameras.new("cam")
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam


def aim(pos, look):
    cam.location = pos
    d = look - pos
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


bpy.context.view_layer.update()


def head_g(key):
    """A figure's head in Godot numbers (Head bone + 8 cm), and its facing (x, z)."""
    root, objs = FIGS[key]
    hp = None
    for o in objs:
        if o.type == "ARMATURE":
            for n in ("mixamorig:Head", "Head", "head"):
                b = o.pose.bones.get(n)
                if b:
                    w = o.matrix_world @ b.head
                    hp = (w.x, w.z + 0.08, -w.y)
                    break
        if hp:
            break
    if hp is None:
        l = root.matrix_world.translation
        hp = (l.x, l.z + 1.62, -l.y)
    r = root.rotation_euler.z
    return Vector(hp), Vector((math.sin(r), 0.0, math.cos(r)))


def resolve(sh):
    """Cutscene.gd _resolve(), in Godot numbers: (cam, look)."""
    if "pos" in sh:
        return Vector(sh["pos"]), Vector(sh.get("look", [0, 1.5, 0]))
    keys = sh["on"] if isinstance(sh["on"], list) else [sh["on"]]
    heads = []; facing = Vector((0, 0, 0))
    for k in keys:
        if k in FIGS:
            h, f = head_g(k); heads.append(h); facing += f
    target = sum(heads, Vector((0, 0, 0))) / len(heads)
    target.y += sh.get("look_h", -0.05)
    dist = sh.get("dist", 1.6)
    if "over" in sh:
        oh, _ = head_g(sh["over"])
        away = Vector((oh.x - target.x, 0, oh.z - target.z)).normalized()
        side = away.cross(Vector((0, 1, 0))) * sh.get("side", 1.0) * sh.get("wide", 0.45)
        cam = oh + away * sh.get("back", 0.9) + side + Vector((0, sh.get("h", 0.12), 0))
    else:
        fwd = Vector((facing.x, 0, facing.z))
        if len(heads) >= 2:
            a, b = heads[0], heads[1]
            fwd2 = Vector((b.z - a.z, 0, a.x - b.x))
            if fwd2.dot(fwd) < 0:
                fwd2 = -fwd2
            fwd = fwd2
        if fwd.length < 0.01:
            fwd = Vector((0, 0, 1))
        fwd.normalize()
        a = math.radians(sh.get("from", 0.0))          # Godot rotated(UP, a)
        fwd = Vector((fwd.x * math.cos(a) + fwd.z * math.sin(a), 0, -fwd.x * math.sin(a) + fwd.z * math.cos(a)))
        cam = target + fwd * dist + Vector((0, sh.get("h", 0.0), 0))
    return cam, target


FIXED_Y = {f.get("name", "?"): f["y"] for f in job.get("figures", []) if "y" in f}


def place(key, x, z, lx, lz):
    root, _ = FIGS[key]
    y = FIXED_Y[key] if key in FIXED_Y else ground(x, z)
    root.location = gv(x, 0.0 if y is None else y, z)
    dx, dz = lx - x, lz - z
    if dx or dz:
        root.rotation_euler = (0.0, 0.0, math.atan2(dx, dz))


for shot in job.get("shots", []):
    for k, v in (shot.get("figs") or {}).items():
        if k in FIGS:
            place(k, *v)
    bpy.context.view_layer.update()
    cam_data.type = "PERSP"
    cam_data.sensor_fit = "VERTICAL"
    cam_data.angle_y = math.radians(shot.get("fov", 40.0))
    cam_data.clip_start = 0.05
    cam_data.clip_end = 1200.0
    c, l = resolve(shot)
    aim(gv(*c), gv(*l))
    scene.render.filepath = os.path.join(job["out"], shot["name"] + ".png")
    bpy.ops.render.render(write_still=True)

plan = job.get("plan")
if plan:
    half = plan.get("half", 9.0)
    cut = plan.get("cut", 3.0)
    cam_data.type = "ORTHO"
    cam_data.sensor_fit = "AUTO"
    cam_data.ortho_scale = half * 2.0
    cam.location = gv(0, 40.0, 0)
    cam.rotation_euler = (0, 0, 0)          # looking straight down, Godot -z (away from the camera side) up the picture
    cam_data.clip_start = 40.0 - cut
    cam_data.clip_end = 80.0
    scene.render.resolution_x = 1000
    scene.render.resolution_y = 1000
    scene.render.filepath = os.path.join(job["out"], "plan.png")
    bpy.ops.render.render(write_still=True)
