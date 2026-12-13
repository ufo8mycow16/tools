# Rat hole for Thrall's cell (Glen 13 Dec). Built Z-up in Blender; front = -Y (= glTF +Z); bottom on z=0.
import bpy, bmesh, math, random
random.seed(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
D = '/home/glend/Documents/LotC_WoW/props_src/rat_hole/'
W, H = 0.34, 0.255
bpy.ops.mesh.primitive_plane_add(size=1)
p = bpy.context.object; p.name = 'RatHole'
p.scale = (W, H, 1); p.rotation_euler = (math.radians(90), 0, 0); p.location = (0, -0.004, H / 2)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
m = bpy.data.materials.new('rat_hole'); m.use_nodes = True
nt = m.node_tree; b = nt.nodes['Principled BSDF']
tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = bpy.data.images.load(D + 'hole.png')
nt.links.new(tex.outputs['Color'], b.inputs['Base Color']); nt.links.new(tex.outputs['Alpha'], b.inputs['Alpha'])
b.inputs['Roughness'].default_value = 1.0
m.blend_method = 'CLIP' if hasattr(m, 'blend_method') else None
p.data.materials.append(m)
stone = bpy.data.materials.new('stone'); stone.use_nodes = True
stone.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.11, 0.10, 0.09, 1)
stone.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 0.9
for k in range(7):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1)
    o = bpy.context.object
    s = random.uniform(0.016, 0.034)
    o.scale = (s * random.uniform(1.0, 1.5), s * random.uniform(0.8, 1.2), s * random.uniform(0.55, 0.8))
    side = random.choice((-1, 1))
    o.location = (side * random.uniform(W * 0.42, W * 0.7), -random.uniform(0.02, 0.10), o.scale[2] * 0.7)
    o.rotation_euler = (0, 0, random.uniform(0, 6.3))
    o.data.materials.append(stone)
chip = bpy.data.materials.new('chip'); chip.use_nodes = True
chip.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.16, 0.11, 0.06, 1)
for k in range(8):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    o.scale = (random.uniform(0.012, 0.028), random.uniform(0.006, 0.012), 0.004)
    o.location = (random.uniform(-W * 0.45, W * 0.45), -random.uniform(0.02, 0.13), 0.002)
    o.rotation_euler = (0, 0, random.uniform(0, 3.1))
    o.data.materials.append(chip)
bpy.ops.object.select_all(action='SELECT'); bpy.context.view_layer.objects.active = p
bpy.ops.object.join()
bpy.ops.export_scene.gltf(filepath=D + 'rat_hole.glb', export_format='GLB')
print('EXPORTED')
