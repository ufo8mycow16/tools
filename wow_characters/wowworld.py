"""wowworld - WoW buildings (WMO), placed props (M2 doodads) and landscape (ADT) -> static .glb sets for Godot.

    python3 wowworld.py wmo <fid> out.glb [--set N] [--no-doodads]
    python3 wowworld.py area <map> <x> <y> <radius> out.glb [--no-terrain]   # world coords of a map, e.g. hillsbradpast
    python3 wowworld.py placements <map>                                    # list buildings placed on a map

Coordinates: WoW world (X north, Y west, Z up) -> glTF (Y up) as (-Y, Z, -X) so the map reads naturally from
above; WMO/M2 local (X, Y, Z) -> glTF (X, Z, -Y). 1 WoW yard = 1 unit (Godot metre).
"""
import os, sys, io, struct, math, json, argparse
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import m2glb
from wowchar import Files, decode_blp, skin_of

TILE = 533.33333; CHUNK = TILE / 16.0; MAPMID = 32 * TILE

def chunks(d, rev=True):
    p = 0; out = []
    while p + 8 <= len(d):
        t = d[p:p+4]; t = (t[::-1] if rev else t).decode('latin1'); n = struct.unpack_from('<I', d, p+4)[0]
        out.append((t, p+8, n)); p += 8 + n
    return out

def quat_mat(x, y, z, w):
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                     [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]], np.float64)

def euler_deg(a, b, c):
    """ADT placement rotation (degrees, as stored) -> 3x3 for local WoW axes in world WoW axes."""
    ra, rb, rc = map(math.radians, (a, b, c))
    # wowdev: rotation applied as Z(b-90) * Y(-a) * X(c) in the placement's frame
    def Rx(t): return np.array([[1,0,0],[0,math.cos(t),-math.sin(t)],[0,math.sin(t),math.cos(t)]])
    def Ry(t): return np.array([[math.cos(t),0,math.sin(t)],[0,1,0],[-math.sin(t),0,math.cos(t)]])
    def Rz(t): return np.array([[math.cos(t),-math.sin(t),0],[math.sin(t),math.cos(t),0],[0,0,1]])
    return Rz(rb + math.pi) @ Ry(-ra) @ Rx(rc)

# glTF from WoW local (x, y, z): (x, z, -y)
L2G = np.array([[1,0,0],[0,0,1],[0,-1,0]], np.float64)

class Mesh:
    def __init__(self, P, N, UV, tri, tex, alpha=False, name='m'):
        self.P, self.N, self.UV, self.tri, self.tex, self.alpha, self.name = P, N, UV, tri, tex, alpha, name

# Real-ESRGAN (Glen's /opt/realesrgan, on the RTX card): WoW's 256-pixel set textures x4 before they go in, cached
# per file ID in upscaled/. Turn off with WOW_NO_UPSCALE=1.
UPSCALE = os.environ.get('WOW_NO_UPSCALE') != '1' and os.path.exists('/opt/realesrgan/realesrgan-ncnn-vulkan')
def upscale(fid, im):
    import subprocess, tempfile
    cache = os.path.join(HERE, 'upscaled'); os.makedirs(cache, exist_ok=True)
    out = os.path.join(cache, f'{fid}.png')
    if not os.path.exists(out):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, 'in.png'); im.save(src)
            subprocess.run(['/opt/realesrgan/realesrgan-ncnn-vulkan', '-g', '1', '-i', src, '-o', out, '-f', 'png',
                            '-n', 'realesrgan-x4plus', '-m', '/opt/realesrgan/models'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try: return Image.open(out).convert('RGBA')
    except Exception: return im

class Texs:
    """file ID -> embedded image index, downsized and JPEG'd unless it has alpha."""
    def __init__(self, F, maxsize=1024): self.F = F; self.cache = {}; self.maxsize = maxsize
    def get(self, fid):
        if fid in self.cache: return self.cache[fid]
        d = self.F.get(fid)
        if d is None: self.cache[fid] = None; return None
        try: im = decode_blp(d)
        except Exception: self.cache[fid] = None; return None
        if UPSCALE and max(im.size) <= 512:
            im = upscale(fid, im)
        if max(im.size) > self.maxsize: im.thumbnail((self.maxsize, self.maxsize), Image.LANCZOS)
        a = np.asarray(im)[..., 3]
        alpha = bool((a < 250).mean() > 0.01)
        buf = io.BytesIO()
        if alpha: im.save(buf, 'PNG'); mime = 'image/png'
        else: im.convert('RGB').save(buf, 'JPEG', quality=95); mime = 'image/jpeg'
        self.cache[fid] = (buf.getvalue(), mime, alpha); return self.cache[fid]

# ------------------------------------------------------------------ WMO
def wmo_meshes(F, T, fid, doodad_set=0, doodads=True, xform=np.eye(4)):
    root = F.get(fid)
    if root is None: print('  missing wmo', fid); return []
    C = {t: (o, n) for t, o, n in chunks(root)}
    o, n = C['MOHD']; nTex, nGroups, nPortals, nLights, nDN, nDD, nDS = struct.unpack_from('<7I', root, o)
    mats = []
    o, n = C['MOMT']
    motx = root[C['MOTX'][0]:C['MOTX'][0]+C['MOTX'][1]] if 'MOTX' in C else None
    for k in range(n // 64):
        flags, shader, blend, t1 = struct.unpack_from('<4I', root, o + 64*k)
        if motx is not None:   # old files: offset into texture names
            nm = motx[t1:motx.find(b'\0', t1)].decode('latin1').lower().replace('\\', '/')
            t1 = F_ids(nm)
        mats.append((t1, blend, flags))
    gfids = list(struct.unpack_from('<%dI' % (C['GFID'][1] // 4), root, C['GFID'][0])) if 'GFID' in C else []
    out = []
    for gi in range(nGroups):
        gfid = gfids[gi] if gi < len(gfids) else 0
        gd = F.get(gfid) if gfid else None
        if gd is None: continue
        top = {t: (o, n) for t, o, n in chunks(gd)}
        if 'MOGP' not in top: continue
        mo, mn = top['MOGP']; body = gd[mo+68:mo+mn]
        S = {}
        for t, so, sn in chunks(body):
            S.setdefault(t, (so, sn))
        if 'MOVT' not in S or 'MOVI' not in S or 'MOBA' not in S: continue
        V = np.frombuffer(body, '<f4', S['MOVT'][1] // 4, S['MOVT'][0]).reshape(-1, 3).astype(np.float64)
        Nn = np.frombuffer(body, '<f4', S['MONR'][1] // 4, S['MONR'][0]).reshape(-1, 3).astype(np.float64) if 'MONR' in S else np.zeros_like(V)
        UV = np.frombuffer(body, '<f4', S['MOTV'][1] // 4, S['MOTV'][0]).reshape(-1, 2).astype(np.float32) if 'MOTV' in S else np.zeros((len(V), 2), np.float32)
        I = np.frombuffer(body, '<u2', S['MOVI'][1] // 2, S['MOVI'][0]).astype(np.int64)
        mopy = np.frombuffer(body, 'u1', S['MOPY'][1], S['MOPY'][0]).reshape(-1, 2) if 'MOPY' in S else None
        P = (V @ L2G.T) @ xform[:3, :3].T + xform[:3, 3]
        N = (Nn @ L2G.T) @ xform[:3, :3].T
        bo, bn = S['MOBA']
        for k in range(bn // 24):
            start, count = struct.unpack_from('<IH', body, bo + 24*k + 12)
            matid = body[bo + 24*k + 23]
            if count == 0 or start + count > len(I): continue
            tri = I[start:start+count].reshape(-1, 3)
            if mopy is not None:   # skip collision-only / invisible faces
                fidx = np.arange(start // 3, start // 3 + len(tri))
                keep = mopy[fidx, 1] != 0xFF
                tri = tri[keep]
            if not len(tri): continue
            t1, blend, flags = mats[matid] if matid < len(mats) else (0, 0, 0)
            if flags & 0x4: pass
            out.append(Mesh(P, N, UV, tri[:, ::-1], t1, blend in (1, 2), f'wmo{fid}_g{gi}'))
    if doodads and nDD:
        o, n = C['MODS']; sets = [struct.unpack_from('<20sIII', root, o + 32*k) for k in range(n // 32)]
        modi = list(struct.unpack_from('<%dI' % (C['MODI'][1] // 4), root, C['MODI'][0])) if 'MODI' in C else None
        o, n = C['MODD']
        dd = []
        for k in range(n // 40):
            nameidx = struct.unpack_from('<I', root, o + 40*k)[0] & 0xFFFFFF
            pos = struct.unpack_from('<3f', root, o + 40*k + 4); q = struct.unpack_from('<4f', root, o + 40*k + 16)
            sc = struct.unpack_from('<f', root, o + 40*k + 32)[0]
            dd.append((nameidx, pos, q, sc))
        use = set()
        for si, (_, first, cnt, _) in enumerate(sets):
            if si == 0 or si == doodad_set: use |= set(range(first, first + cnt))
        for k in sorted(use):
            if k >= len(dd): continue
            nameidx, pos, q, sc = dd[k]
            mfid = modi[nameidx] if modi and nameidx < len(modi) else 0
            if not mfid: continue
            R = L2G @ quat_mat(*q) @ L2G.T
            M = np.eye(4); M[:3, :3] = R * sc; M[:3, 3] = np.array(pos) @ L2G.T
            out += m2_static(F, mfid, xform @ M)
    return out

_names = None
def F_ids(name):
    global _names
    if _names is None:
        _names = {}
        for line in open(os.path.join(HERE, 'listfile.csv'), encoding='utf8', errors='replace'):
            i, _, nm = line.rstrip('\r\n').partition(';')
            if i.isdigit(): _names[nm.lower()] = int(i)
    return _names.get(name.replace('.mdx', '.m2').replace('.mdl', '.m2'), 0)

# ------------------------------------------------------------------ M2 doodads (static, rest pose)
_m2cache = {}
def m2_static(F, fid, M):
    if fid not in _m2cache:
        p = F.path(fid)
        if p is None: _m2cache[fid] = None
        else:
            try:
                mdl = m2glb.M2(p, F.get); sk = skin_of(F, p)
                V = mdl.vertices(); vmap, idx, subs, batches = m2glb.skin_sections(sk)
                tex = mdl.textures(); tl = mdl.u16list(0x80); mats = mdl.materials()
                lv = V[vmap]
                P0 = lv['p'].astype(np.float64) @ L2G.T; N0 = lv['n'].astype(np.float64) @ L2G.T; UV = lv['uv'].astype(np.float32)
                parts = []
                for b in batches:
                    if b['layer'] != 0: continue
                    sub = subs[b['sub']]
                    if sub['id'] not in (0,) and sub['id'] % 100 not in (0, 1): continue
                    ti = tl[b['tcombo']] if b['tcombo'] < len(tl) else 0
                    ttype = tex[ti][0] if ti < len(tex) else 0
                    tf = mdl.txid[ti] if ttype == 0 and ti < len(mdl.txid) else 0
                    if not tf: continue
                    blend = mats[b['mat']][1] if b['mat'] < len(mats) else 0
                    if blend >= 2 and blend not in (1,): continue    # skip additive glows
                    tri = idx[sub['istart']:sub['istart'] + sub['icount']].astype(np.int64).reshape(-1, 3)[:, ::-1]
                    parts.append((tri, tf, blend == 1))
                _m2cache[fid] = (P0, N0, UV, parts)
            except Exception as e:
                print('  m2 fail', fid, e); _m2cache[fid] = None
    c = _m2cache[fid]
    if c is None: return []
    P0, N0, UV, parts = c
    P = P0 @ M[:3, :3].T + M[:3, 3]; N = N0 @ M[:3, :3].T
    return [Mesh(P, N, UV, tri, tf, al, f'm2_{fid}') for tri, tf, al in parts]

# ------------------------------------------------------------------ ADT terrain (+ placements)
def world_to_g(x, y, z): return np.array([-y, z, -x], np.float64)

def adt_files(F, mapname, tx, ty, local_dir=None):
    out = {}
    for suf in ('', '_obj0', '_tex0'):
        nm = f'{mapname}_{tx}_{ty}{suf}.adt'
        p = os.path.join(local_dir, nm) if local_dir else None
        if p and os.path.exists(p): out[suf] = open(p, 'rb').read()
        else:
            fid = F_ids(f'world/maps/{mapname}/{nm}')
            out[suf] = F.get(fid) if fid else None
    return out

CUTS = []
CUT = None
if os.environ.get('CUT_BOX'):
    _c = json.loads(os.environ['CUT_BOX'])
    CUT = {'R': np.array(_c['R']), 't': np.array(_c['t']), 'min': _c['min'], 'max': _c['max']}


def terrain_meshes(F, T, mapname, cx, cy, radius, local_dir=None):
    """Heightfield chunks of the ADT tiles around world (cx, cy), textured with the map's minimap image."""
    meshes = []
    tiles = set()
    steps = [-radius + k * (TILE / 2.0) for k in range(int(2 * radius / (TILE / 2.0)) + 1)] + [radius]   # every tile, not just the corners
    for dx in steps:
        for dy in steps:
            tx = int((MAPMID - (cy + dy)) // TILE); ty = int((MAPMID - (cx + dx)) // TILE)
            tiles.add((tx, ty))
    for tx, ty in sorted(tiles):
        f = adt_files(F, mapname, tx, ty, local_dir)
        d = f.get('')
        if not d: continue
        mm = minimap(F, mapname, tx, ty)
        for t, o, n in chunks(d):
            if t != 'MCNK': continue
            ix, iy = struct.unpack_from('<II', d, o + 4)
            px, py, pz = struct.unpack_from('<3f', d, o + 104)
            # skip chunks too far away
            if abs(px - cx) > radius + CHUNK or abs(py - cy) > radius + CHUNK: continue
            sub = {st: (so, sn) for st, so, sn in chunks(d[o+128:o+n])}
            if 'MCVT' not in sub: continue
            so = o + 128 + sub['MCVT'][0]
            h = np.frombuffer(d, '<f4', 145, so).astype(np.float64)
            # 9x9 outer + 8x8 inner vertices
            verts = []; uvs = []
            k = 0
            for r in range(17):
                cols = 9 if r % 2 == 0 else 8
                for c in range(cols):
                    xo = c * (CHUNK / 8) + (0 if r % 2 == 0 else CHUNK / 16)
                    yo = r * (CHUNK / 16)
                    wx = px - yo; wy = py - xo; wz = pz + h[k]; k += 1
                    verts.append(world_to_g(wx, wy, wz))
                    gu = ((ix * 8 + (xo / (CHUNK / 8))) / 128.0); gv = ((iy * 8 + (yo / (CHUNK / 8))) / 128.0)
                    uvs.append((gu, gv))
            verts = np.array(verts); uvs = np.array(uvs, np.float32)
            def oi(r, c): return r * 17 + c        # outer index (row r of 9, col c)
            def ii(r, c): return r * 17 + 9 + c    # inner index
            # holes in the ground (where a building's cellar goes down into the hill): skip those squares
            flags = struct.unpack_from('<I', d, o)[0]
            if flags & 0x10000:
                hb = d[o + 0x14:o + 0x1C]
                hole = lambda r, c: bool(hb[r] >> c & 1)
            else:
                hl = struct.unpack_from('<H', d, o + 0x3C)[0]
                hole = lambda r, c: bool(hl >> ((r // 2) * 4 + (c // 2)) & 1)
            tri = []
            for r in range(8):
                for c in range(8):
                    if hole(r, c): continue
                    a, b, cc, dd, m = oi(r, c), oi(r, c+1), oi(r+1, c), oi(r+1, c+1), ii(r, c)
                    tri += [(a, b, m), (b, dd, m), (dd, cc, m), (cc, a, m)]
            if not tri: continue
            tri = np.array(tri, np.int64)
            if CUT is not None:
                # no ground inside a building's footprint (its cellars go down into the hill) - CUT_BOX env
                raw = verts - np.array(world_to_g(cx, cy, 0))
                cen = raw[tri].mean(1) - CUT['t']
                k = cen @ CUT['R']            # into the building's own axes (R orthonormal: R^T x)
                inside = (k[:, 0] > CUT['min'][0]) & (k[:, 0] < CUT['max'][0]) & (k[:, 2] > CUT['min'][1]) & (k[:, 2] < CUT['max'][1])
                tri = tri[~inside]
                if len(tri) == 0: continue
            for cut in CUTS:
                cen = verts[tri].mean(1)
                loc = cen @ cut['Minv'][:3, :3].T + cut['Minv'][:3, 3]
                inside = (loc[:, 0] > cut['lo'][0]) & (loc[:, 0] < cut['hi'][0]) & (loc[:, 2] > cut['lo'][2]) & (loc[:, 2] < cut['hi'][2])
                tri = tri[~inside]
            if len(tri) == 0: continue
            # normals from geometry
            N = np.zeros_like(verts)
            fn = np.cross(verts[tri[:, 1]] - verts[tri[:, 0]], verts[tri[:, 2]] - verts[tri[:, 0]])
            for j in range(3): np.add.at(N, tri[:, j], fn)
            N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
            if N[:, 1].mean() < 0: tri = tri[:, ::-1]; N = -N
            meshes.append(Mesh(verts, N, uvs, tri, ('minimap', mapname, tx, ty) if mm else 0, False, f'terrain_{tx}_{ty}'))
    return meshes

def minimap(F, mapname, tx, ty):
    for nm in (f'world/minimaps/{mapname}/map{tx:02d}_{ty:02d}.blp', f'world/minimaps/{mapname}/map_{tx}_{ty}.blp'):
        fid = F_ids(nm)
        if fid and F.get(fid): return fid
    return 0

def placements(F, mapname, local_dir=None, near=None):
    """Every WMO and M2 placed on the map's tiles (from the _obj0 files). near=(x, y, r) limits it to the tiles
    around that world spot; tiles not in the local folder come from the game files."""
    wmos, m2s = [], []
    wdt = None
    tiles = []
    TS = 533.3333
    for tx in range(64):
        for ty in range(64):
            if near:
                x, y, r = near
                # tile tx covers world y from MAPMID - (tx+1)*TS .. MAPMID - tx*TS; ty the same for x
                if not (MAPMID - (tx + 1) * TS - r - 600 <= y <= MAPMID - tx * TS + r + 600): continue
                if not (MAPMID - (ty + 1) * TS - r - 600 <= x <= MAPMID - ty * TS + r + 600): continue
            nm = f'{mapname}_{tx}_{ty}_obj0.adt'
            p = os.path.join(local_dir, nm) if local_dir else None
            if p and os.path.exists(p): tiles.append((tx, ty, open(p, 'rb').read()))
            elif near:
                fid = F_ids(f'world/maps/{mapname}/{nm}')
                d = F.get(fid) if fid else None
                if d: tiles.append((tx, ty, d))
    for tx, ty, d in tiles:
        for t, o, n in chunks(d):
            if t == 'MODF':
                for k in range(n // 64):
                    nid, uid = struct.unpack_from('<II', d, o + 64*k)
                    pos = struct.unpack_from('<3f', d, o + 64*k + 8); rot = struct.unpack_from('<3f', d, o + 64*k + 20)
                    fl, dset, nset, sc = struct.unpack_from('<4H', d, o + 64*k + 56)
                    wmos.append(dict(fid=nid, uid=uid, pos=pos, rot=rot, flags=fl, set=dset, scale=(sc / 1024.0) if (fl & 4) else 1.0))
            if t == 'MDDF':
                for k in range(n // 36):
                    nid, uid = struct.unpack_from('<II', d, o + 36*k)
                    pos = struct.unpack_from('<3f', d, o + 36*k + 8); rot = struct.unpack_from('<3f', d, o + 36*k + 20)
                    sc, fl = struct.unpack_from('<HH', d, o + 36*k + 32)
                    m2s.append(dict(fid=nid, uid=uid, pos=pos, rot=rot, scale=sc / 1024.0, flags=fl))
    # de-duplicate by unique id (objects crossing tile borders are listed in each tile)
    def dd(lst):
        seen = {}; [seen.setdefault(x['uid'], x) for x in lst]; return list(seen.values())
    return dd(wmos), dd(m2s)

def placed_matrix(pl):
    """ADT placement -> 4x4 from local WoW axes to glTF world. ADT positions are stored as (X, Y, Z) with the map's
    origin at the corner: world = (MAPMID - pos.z, MAPMID - pos.x, pos.y)."""
    x, y, z = pl['pos']; a, b, c = pl['rot']
    wx, wy, wz = MAPMID - z, MAPMID - x, y
    R = np.eye(3)
    ra, rb, rc = map(math.radians, (a, b, c))
    def Rx(t): return np.array([[1,0,0],[0,math.cos(t),-math.sin(t)],[0,math.sin(t),math.cos(t)]])
    def Ry(t): return np.array([[math.cos(t),0,math.sin(t)],[0,1,0],[-math.sin(t),0,math.cos(t)]])
    def Rz(t): return np.array([[math.cos(t),-math.sin(t),0],[math.sin(t),math.cos(t),0],[0,0,1]])
    Rw = Rz(math.radians(b + 180)) @ Ry(math.radians(-a)) @ Rx(math.radians(c))   # local WoW -> world WoW
    W2G = np.array([[0,-1,0],[0,0,1],[-1,0,0]], np.float64)                       # world WoW -> glTF
    G2L = L2G.T                                                                 # glTF-local -> WoW local
    M = np.eye(4); M[:3, :3] = W2G @ Rw @ G2L * pl.get('scale', 1.0); M[:3, 3] = W2G @ np.array([wx, wy, wz])
    return M

# ------------------------------------------------------------------ write
def write_glb(meshes, T, out, origin=np.zeros(3), markers=None, max_tris=None):
    G = m2glb.GLB(); matcache = {}
    groups = {}
    for m in meshes:
        key = (m.tex, m.alpha)
        groups.setdefault(key, []).append(m)
    nodes = []
    for (tex, alpha), ms in groups.items():
        P = []; N = []; UV = []; TRI = []; base = 0
        for m in ms:
            used = np.unique(m.tri)
            remap = -np.ones(len(m.P), np.int64); remap[used] = np.arange(len(used))
            P.append(m.P[used] - origin); N.append(m.N[used]); UV.append(m.UV[used]); TRI.append(remap[m.tri] + base); base += len(used)
        P = np.concatenate(P).astype(np.float32); N = np.concatenate(N).astype(np.float32); UV = np.concatenate(UV).astype(np.float32)
        TRI = np.concatenate(TRI).astype(np.uint32).reshape(-1)
        nl = np.linalg.norm(N, axis=1, keepdims=True); N = np.where(nl > 1e-6, N / np.maximum(nl, 1e-9), np.array([0, 1, 0], np.float32)).astype(np.float32)
        mat = dict(name=str(tex), pbrMetallicRoughness=dict(metallicFactor=0.0, roughnessFactor=0.9), doubleSided=True)
        img = None
        if isinstance(tex, tuple) and tex[0] == 'minimap':
            img = T.get(minimap(T.F, tex[1], tex[2], tex[3]))
        elif tex:
            img = T.get(tex)
        if img:
            data, mime, has_a = img
            G.j['images'].append(dict(bufferView=G.view(data), mimeType=mime))
            G.j['textures'].append(dict(source=len(G.j['images']) - 1, sampler=0))
            mat['pbrMetallicRoughness']['baseColorTexture'] = dict(index=len(G.j['textures']) - 1)
            if alpha and has_a: mat['alphaMode'] = 'MASK'; mat['alphaCutoff'] = 0.5
        else:
            mat['pbrMetallicRoughness']['baseColorFactor'] = [0.5, 0.5, 0.5, 1]
        G.j['materials'].append(mat)
        prim = dict(attributes=dict(POSITION=G.acc(P, 5126, 'VEC3', 34962, minmax=True), NORMAL=G.acc(N, 5126, 'VEC3', 34962),
                                    TEXCOORD_0=G.acc(UV, 5126, 'VEC2', 34962)), indices=G.acc(TRI, 5125, 'SCALAR', 34963),
                    material=len(G.j['materials']) - 1)
        G.j['meshes'].append(dict(name=str(tex), primitives=[prim]))
        nodes.append(len(G.j['nodes'])); G.j['nodes'].append(dict(name=f'set_{len(nodes)}', mesh=len(G.j['meshes']) - 1))
    for nm, pos in (markers or {}).items():
        nodes.append(len(G.j['nodes'])); G.j['nodes'].append(dict(name=nm, translation=[float(v) for v in (np.array(pos) - origin)]))
    G.j['scenes'][0]['nodes'] = nodes
    for k in ('skins', 'animations'): G.j[k] = []
    G.j.setdefault('asset', {})['extras'] = dict(origin=[float(v) for v in origin])
    G.save(out)
    print('wrote', out, 'groups', len(groups), 'tris', sum(len(m.tri) for m in meshes))

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('cmd'); ap.add_argument('args', nargs='*')
    ap.add_argument('--set', type=int, default=0); ap.add_argument('--no-doodads', action='store_true')
    ap.add_argument('--no-terrain', action='store_true'); ap.add_argument('--local', default=os.path.join(HERE, 'durnholde', 'maps'))
    a = ap.parse_args(); F = Files(); T = Texs(F); T.F = F
    if a.cmd == 'wmo':
        ms = wmo_meshes(F, T, int(a.args[0]), a.set, not a.no_doodads)
        write_glb(ms, T, a.args[1])
    elif a.cmd == 'placements':
        w, m = placements(F, a.args[0], a.local)
        for x in sorted(w, key=lambda x: x['fid']): print(x['fid'], x['pos'], x['rot'], x['set'])
        print(len(w), 'wmos', len(m), 'm2')
    elif a.cmd == 'area':
        mapname, cx, cy, r, out = a.args[0], float(a.args[1]), float(a.args[2]), float(a.args[3]), a.args[4]
        w, m = placements(F, mapname, a.local, near=(cx, cy, r))
        # CUT_WMO=fid[,fid]: no ground inside those buildings' own boxes (their cellars go down into the hill) - the
        # building's exact footprint, so the ground right outside its walls stays
        for cf in [int(v) for v in os.environ.get('CUT_WMO', '').split(',') if v]:
            for pl in w:
                if pl['fid'] != cf: continue
                root = F.get(cf); C = {t_: (o_, n_) for t_, o_, n_ in chunks(root)}
                # only under its INDOOR rooms (each group's own box), not the whole building's box - that took
                # the ground out round the outside of the walls too (black gaps)
                gfids = list(struct.unpack_from('<%dI' % (C['GFID'][1] // 4), root, C['GFID'][0])) if 'GFID' in C else []
                Minv = np.linalg.inv(placed_matrix(pl))
                for gf in gfids:
                    gd = F.get(gf) if gf else None
                    if gd is None: continue
                    top = {t_: (o_, n_) for t_, o_, n_ in chunks(gd)}
                    if 'MOGP' not in top: continue
                    mo = top['MOGP'][0]
                    flags = struct.unpack_from('<I', gd, mo + 8)[0]
                    if not flags & 0x2000: continue          # outdoor group
                    bb = np.array(struct.unpack_from('<6f', gd, mo + 12)).reshape(2, 3)
                    corners = np.array([[x_, y_, z_] for x_ in bb[:, 0] for y_ in bb[:, 1] for z_ in bb[:, 2]]) @ L2G.T
                    CUTS.append(dict(Minv=Minv, lo=corners.min(0) + 0.2, hi=corners.max(0) - 0.2))
                print('cut ground under wmo', cf, 'indoor rooms', len(CUTS))
        ms = [] if a.no_terrain else terrain_meshes(F, T, mapname, cx, cy, r, a.local)
        for pl in w:
            M = placed_matrix(pl); wp = M[:3, 3]
            g = world_to_g(cx, cy, 0)
            if abs(wp[0] - g[0]) > r or abs(wp[2] - g[2]) > r: continue
            ms += wmo_meshes(F, T, pl['fid'], pl['set'], not a.no_doodads, M)
        for pl in m:
            M = placed_matrix(pl); wp = M[:3, 3]; g = world_to_g(cx, cy, 0)
            if abs(wp[0] - g[0]) > r or abs(wp[2] - g[2]) > r: continue
            ms += m2_static(F, pl['fid'], M)
        origin = world_to_g(cx, cy, 0)
        if ms: origin[1] = float(np.median(np.concatenate([x.P[:, 1] for x in ms[:50]])))
        write_glb(ms, T, out, origin)
