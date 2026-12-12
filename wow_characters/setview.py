"""Quick look at a static set glb: plan view from above with everything above a height cut away, or a view from a
point. Flat-shaded, textured by each triangle's centre colour. Coordinates printed on a grid so markers can be chosen.
    python3 setview.py set.glb out.png plan [ycut] [ymin] [x0 z0 x1 z1]
    python3 setview.py set.glb out.png eye x y z yaw_deg [fov]
"""
import sys, json, struct, io, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

def load(path):
    b = open(path, 'rb').read(); jl = struct.unpack_from('<I', b, 12)[0]; j = json.loads(b[20:20+jl]); bo = 20 + jl + 8
    def acc(i):
        a = j['accessors'][i]; bv = j['bufferViews'][a['bufferView']]
        dt = {5126: '<f4', 5125: '<u4', 5123: '<u2'}[a['componentType']]; n = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[a['type']]
        return np.frombuffer(b, dt, a['count']*n, bo + bv['byteOffset']).reshape(a['count'], n)
    out = []; marks = {}
    for nd in j['nodes']:
        if 'mesh' not in nd:
            if 'translation' in nd: marks[nd['name']] = nd['translation']
            continue
        for p in j['meshes'][nd['mesh']]['primitives']:
            mat = j['materials'][p['material']]; pbr = mat['pbrMetallicRoughness']
            if 'baseColorTexture' in pbr:
                img = j['images'][j['textures'][pbr['baseColorTexture']['index']]['source']]; bv = j['bufferViews'][img['bufferView']]
                tex = np.asarray(Image.open(io.BytesIO(b[bo+bv['byteOffset']:bo+bv['byteOffset']+bv['byteLength']])).convert('RGBA'))
            else:
                tex = np.full((1, 1, 4), 128, np.uint8)
            out.append((acc(p['attributes']['POSITION']), acc(p['attributes']['TEXCOORD_0']), acc(p['indices']).reshape(-1, 3), tex))
    return out, marks

def colours(P, UV, T, tex):
    th, tw = tex.shape[:2]; u = UV[T].mean(1)
    c = tex[((u[:, 1] % 1.0) * th).astype(int) % th, ((u[:, 0] % 1.0) * tw).astype(int) % tw]
    n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]); n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
    shade = 0.55 + 0.45 * np.abs(n @ np.array([0.3, 0.85, 0.4]))
    return np.clip(c[:, :3] * shade[:, None], 0, 255).astype(int), c[:, 3]

def plan(prims, marks, out, ycut=1e9, ymin=-1e9, box=None, W=1400):
    allp = np.vstack([p[0] for p in prims])
    if box: x0, z0, x1, z1 = box
    else: x0, z0 = allp[:, 0].min(), allp[:, 2].min(); x1, z1 = allp[:, 0].max(), allp[:, 2].max()
    sc = W / max(x1 - x0, z1 - z0); H = int((z1 - z0) * sc) + 1; Wd = int((x1 - x0) * sc) + 1
    tris = []
    for P, UV, T, tex in prims:
        cy = P[T][:, :, 1].mean(1); keep = (P[T][:, :, 1].max(1) < ycut) & (cy > ymin)
        if not keep.any(): continue
        col, a = colours(P, UV, T[keep], tex)
        for t, cc, aa, h in zip(T[keep], col, a, cy[keep]):
            if aa < 100: continue
            tris.append((h, [((P[k, 0] - x0) * sc, (P[k, 2] - z0) * sc) for k in t], tuple(cc)))
    tris.sort(key=lambda r: r[0])
    im = Image.new('RGB', (Wd, H), (20, 20, 30)); d = ImageDraw.Draw(im)
    for _, pts, c in tris: d.polygon(pts, fill=c)
    step = 10 ** math.floor(math.log10(max(x1 - x0, 1) / 4)); step = step * (2 if (x1 - x0) / step > 12 else 1)
    for gx in np.arange(math.ceil(x0 / step) * step, x1, step):
        X = (gx - x0) * sc; d.line([(X, 0), (X, H)], fill=(255, 255, 0)); d.text((X + 2, 2), f'x{gx:.0f}', fill=(255, 255, 0))
    for gz in np.arange(math.ceil(z0 / step) * step, z1, step):
        Z = (gz - z0) * sc; d.line([(0, Z), (Wd, Z)], fill=(0, 255, 255)); d.text((2, Z + 2), f'z{gz:.0f}', fill=(0, 255, 255))
    for nm, p in marks.items():
        X, Z = (p[0] - x0) * sc, (p[2] - z0) * sc; d.ellipse([X - 4, Z - 4, X + 4, Z + 4], fill=(255, 0, 0)); d.text((X + 5, Z - 5), nm, fill=(255, 80, 80))
    im.save(out)
    print('plan', out, 'x', round(x0, 1), round(x1, 1), 'z', round(z0, 1), round(z1, 1), 'y', round(allp[:, 1].min(), 1), round(allp[:, 1].max(), 1))

def eye(prims, out, ex, ey, ez, yaw, fov=70, W=1000, H=600):
    yr = math.radians(yaw); fwd = np.array([math.sin(yr), 0, math.cos(yr)]); right = np.array([math.cos(yr), 0, -math.sin(yr)]); up = np.array([0, 1, 0])
    f = (W / 2) / math.tan(math.radians(fov) / 2); E = np.array([ex, ey, ez])
    tris = []
    for P, UV, T, tex in prims:
        Q = P - E; z = Q @ fwd; x = Q @ right; y = Q @ up
        keep = (z[T] > 0.2).all(1) & ((z[T]).min(1) < 80)
        if not keep.any(): continue
        col, a = colours(P, UV, T[keep], tex)
        sx = W / 2 - f * x / np.maximum(z, 0.2); sy = H / 2 - f * y / np.maximum(z, 0.2)
        for t, cc, aa in zip(T[keep], col, a):
            if aa < 100: continue
            pts = [(sx[k], sy[k]) for k in t]
            if max(abs(p[0]) for p in pts) > 4 * W: continue
            tris.append((-z[t].mean(), pts, tuple(cc)))
    tris.sort(key=lambda r: r[0])
    im = Image.new('RGB', (W, H), (90, 110, 140)); d = ImageDraw.Draw(im)
    for _, pts, c in tris: d.polygon(pts, fill=c)
    im.save(out); print('eye', out)

if __name__ == '__main__':
    prims, marks = load(sys.argv[1]); out = sys.argv[2]; mode = sys.argv[3]; a = [float(x) for x in sys.argv[4:]]
    if mode == 'plan':
        plan(prims, marks, out, a[0] if a else 1e9, a[1] if len(a) > 1 else -1e9, a[2:6] if len(a) >= 6 else None)
    else:
        eye(prims, out, *a)
