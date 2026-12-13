"""Re-texture a finished .glb: every embedded picture up to 512 px goes through Real-ESRGAN (x4, capped), the
geometry is left exactly as it is. python3 retex_glb.py in.glb out.glb [maxsize]"""
import sys, json, struct, io, os, tempfile
from PIL import Image
import wowsmooth

src, dst = sys.argv[1], sys.argv[2]
cap = int(sys.argv[3]) if len(sys.argv) > 3 else 1024
d = open(src, 'rb').read()
jl = struct.unpack_from('<I', d, 12)[0]
j = json.loads(d[20:20 + jl])
o = 20 + jl
bl = struct.unpack_from('<I', d, o)[0]
binb = d[o + 8:o + 8 + bl]
views = [binb[v.get('byteOffset', 0):v.get('byteOffset', 0) + v['byteLength']] for v in j['bufferViews']]
done = 0
td = tempfile.mkdtemp()
for k, im in enumerate(j.get('images', [])):
    if 'bufferView' not in im: continue
    raw = views[im['bufferView']]
    try: pic = Image.open(io.BytesIO(raw)); pic.load()
    except Exception: continue
    if max(pic.size) > 512: continue
    p = os.path.join(td, f'{k}.png'); pic.save(p)
    up = wowsmooth.upscale_png(p, cap)
    if up == p: continue
    big = Image.open(up)
    buf = io.BytesIO()
    if im.get('mimeType') == 'image/png' or big.mode == 'RGBA':
        big.save(buf, 'PNG'); im['mimeType'] = 'image/png'
    else:
        big.convert('RGB').save(buf, 'JPEG', quality=93); im['mimeType'] = 'image/jpeg'
    views[im['bufferView']] = buf.getvalue(); done += 1
out = bytearray()
for v, data in zip(j['bufferViews'], views):
    while len(out) % 4: out.append(0)
    v['byteOffset'] = len(out); v['byteLength'] = len(data); out += data
while len(out) % 4: out.append(0)
j['buffers'][0]['byteLength'] = len(out)
js = json.dumps(j, separators=(',', ':')).encode()
js += b' ' * ((4 - len(js) % 4) % 4)
with open(dst, 'wb') as f:
    f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(out)))
    f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js)
    f.write(struct.pack('<II', len(out), 0x004E4942)); f.write(out)
print('retextured', done, 'pictures ->', dst)
