"""Wrap a glb's scene in one node moved by (x, y, z), e.g. to line a rebuilt set up with the old one:
    python3 shift_glb.py in.glb out.glb x y z"""
import sys, json, struct
b = open(sys.argv[1], 'rb').read(); jl = struct.unpack_from('<I', b, 12)[0]; j = json.loads(b[20:20+jl]); rest = b[20+jl:]
sc = j['scenes'][j.get('scene', 0)]
j['nodes'].append({'name': 'Shifted', 'translation': [float(v) for v in sys.argv[3:6]], 'children': sc['nodes']})
sc['nodes'] = [len(j['nodes']) - 1]
js = json.dumps(j, separators=(',', ':')).encode(); js += b' ' * ((4 - len(js) % 4) % 4)
out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + len(rest)) + struct.pack('<II', len(js), 0x4E4F534A) + js + rest
open(sys.argv[2], 'wb').write(out)
