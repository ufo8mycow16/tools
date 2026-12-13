"""Fit a downloaded model as a game prop: real size, sitting on the floor, centred.
blender -b --python prop_fit.py -- in.glb out.glb size_m [flat]    (size = its longest side across the floor)"""
import bpy, sys, math
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]
src, out, size = a[0], a[1], float(a[2])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if len(meshes) > 1:
    bpy.ops.object.join()
ob = bpy.context.active_object
for o in list(bpy.data.objects):
    if o != ob:
        bpy.data.objects.remove(o)
pts = [v.co.copy() for v in ob.data.vertices]
mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))); mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
dims = mx - mn
s = size / max(dims.x, dims.y)
for v in ob.data.vertices:
    v.co = Vector(((v.co.x - (mn.x + mx.x) / 2) * s, (v.co.y - (mn.y + mx.y) / 2) * s, (v.co.z - mn.z) * s))
print("DIMS", tuple(round(d * s, 3) for d in dims))
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB")
