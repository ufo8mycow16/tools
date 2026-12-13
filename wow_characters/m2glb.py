"""WoW M2 (Legion+ MD21) character -> rigged, animated .glb for Godot.
Format notes follow WoW Model Viewer's reader (Source/games/wow) and the wowdev wiki.
Usage: python3 m2glb.py model.m2 model00.skin out.glb tex_type=png ... [--geosets 0,1,401,...] [--anims 0:Stand,4:Walk]
"""
import struct, json, sys, argparse, numpy as np

def chunks(m):
    p, ch = 0, {}
    while p + 8 <= len(m):
        t = m[p:p+4].decode('latin1'); n = struct.unpack_from('<I', m, p+4)[0]
        ch[t] = (p+8, n); p += 8 + n
    return ch

# WoW model space (X fwd, Y left, Z up) -> glTF (Y up, model faces +Z); cyclic, keeps handedness
def cv(a):
    a = np.asarray(a, np.float32)
    return np.stack([a[..., 1], a[..., 2], a[..., 0]], -1)
def cq(q):  # q = (x,y,z,w) in WoW axes
    q = np.asarray(q, np.float32)
    return np.stack([q[..., 1], q[..., 2], q[..., 0], q[..., 3]], -1)

class _Buf:
    def __init__(self, d): self.d = d
    def arr(self, off): return struct.unpack_from('<II', self.d, off)

class M2:
    def __init__(self, path, get_file=None):
        m = open(path, 'rb').read(); ch = chunks(m)
        o, n = ch['MD21']; self.d = m[o:o+n]
        self.txid = []
        if 'TXID' in ch:
            o, n = ch['TXID']; self.txid = list(struct.unpack_from('<%dI' % (n//4), m, o))
        # where bones / sequences / attachments live: in the model, or (Shadowlands+) in a .skel file
        self.bone_src, self.bone_off = self, 0x2C
        self.seq_src, self.seq_off = self, 0x1C
        self.att_src, self.att_off = self, 0xF0
        self.skid = struct.unpack_from('<I', m, ch['SKID'][0])[0] if 'SKID' in ch else 0
        self.afid = {}
        if 'AFID' in ch:
            o, n = ch['AFID']
            for k in range(n // 8):
                aid, sub, fid = struct.unpack_from('<HHI', m, o + 8*k)
                if fid: self.afid[(aid, sub)] = fid
        if self.skid and get_file:
            self.load_skel(get_file)
    def load_skel(self, get_file, fid=None):
        sk = get_file(fid or self.skid); ch = chunks(sk)
        if 'SKPD' in ch:   # parent skeleton: its data first, this file's chunks override
            parent = struct.unpack_from('<I', sk, ch['SKPD'][0] + 8)[0]
            if parent: self.load_skel(get_file, parent)
        def buf(tag):
            o, n = ch[tag]; return _Buf(sk[o:o+n])
        if 'SKB1' in ch: self.bone_src, self.bone_off = buf('SKB1'), 0
        if 'SKS1' in ch: self.seq_src, self.seq_off = buf('SKS1'), 8   # global loops first, then sequences
        if 'SKA1' in ch: self.att_src, self.att_off = buf('SKA1'), 0
        if 'AFID' in ch:   # external .anim files: (animation id, variation) -> file ID
            o, n = ch['AFID']
            for k in range(n // 8):
                aid, sub, fid = struct.unpack_from('<HHI', sk, o + 8*k)
                if fid: self.afid[(aid, sub)] = fid
    def arr(self, off): return struct.unpack_from('<II', self.d, off)
    def sequences(self):
        n, o = self.seq_src.arr(self.seq_off)
        return [struct.unpack_from('<HHIfI', self.seq_src.d, o + 64*i) for i in range(n)]
    def vertices(self):
        n, o = self.arr(0x3C)
        dt = np.dtype([('p', '<f4', 3), ('w', 'u1', 4), ('b', 'u1', 4), ('n', '<f4', 3), ('uv', '<f4', 2), ('uv2', '<f4', 2)])
        return np.frombuffer(self.d, dt, n, o)
    def textures(self):
        n, o = self.arr(0x50)
        return [struct.unpack_from('<II', self.d, o + 16*i) for i in range(n)]
    def u16list(self, off):
        n, o = self.arr(off); return list(struct.unpack_from('<%dH' % n, self.d, o)) if n else []
    def materials(self):
        n, o = self.arr(0x70); return [struct.unpack_from('<HH', self.d, o + 4*i) for i in range(n)]
    def anim_data(self, anim_id, sub, get_file):
        """The data block of an external .anim file (bone tracks), or None."""
        fid = self.afid.get((anim_id, sub))
        if not fid: return None
        a = get_file(fid)
        if not a: return None
        if a[:4] in (b'AFM2', b'AFSA', b'AFSB'):
            ch = chunks(a)
            tag = 'AFSB' if 'AFSB' in ch else 'AFM2'
            if tag not in ch: return None
            o, n = ch[tag]; return _Buf(a[o:o+n])
        return _Buf(a)    # old style: the whole file is the data
    def track(self, off, kind, seq, src=None, data=None):
        S = src or self.bone_src
        D = data or S
        interp, gseq = struct.unpack_from('<Hh', S.d, off)
        nt, ot = S.arr(off+4); nv, ov = S.arr(off+12)
        if gseq >= 0 or seq >= nt: return None, None
        cnt, o = S.arr(ot + 8*seq); vc, vo = S.arr(ov + 8*seq)
        if cnt == 0 or vc == 0 or o + 4*cnt > len(D.d): return None, None
        S = D
        times = np.frombuffer(S.d, '<u4', cnt, o).astype(np.float32) / 1000.0
        if kind == 'q':
            raw = np.frombuffer(S.d, '<i2', vc*4, vo).reshape(-1, 4).astype(np.float32)
            v = np.where(raw < 0, raw + 32768, raw - 32767) / 32767.0
            v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
        else:
            v = np.frombuffer(S.d, '<f4', vc*3, vo).reshape(-1, 3).astype(np.float32)
        return times, v
    def bones(self):
        S = self.bone_src
        n, o = S.arr(self.bone_off); out = []
        for i in range(n):
            b = o + 88*i
            kb, fl, par, sub, crc = struct.unpack_from('<iIhHI', S.d, b)
            piv = struct.unpack_from('<3f', S.d, b + 76)
            out.append(dict(parent=par, pivot=np.array(piv, np.float32), t=b+16, r=b+36, s=b+56, key=kb, crc=crc, src=S))
        return out
    def attachments(self):
        S = self.att_src
        n, o = S.arr(self.att_off); out = {}
        for i in range(n):
            aid, bone, _ = struct.unpack_from('<IHH', S.d, o + 40*i)
            pos = struct.unpack_from('<3f', S.d, o + 40*i + 8)
            out[aid] = (bone, cv(np.array(pos, np.float32)))
        return out

def skin_sections(path):
    s = open(path, 'rb').read()
    A = lambda k: struct.unpack_from('<II', s, 4 + 8*k)
    nv, ov = A(0); ni, oi = A(1); nsub, osub = A(3); nb, ob = A(4)
    vmap = np.frombuffer(s, '<u2', nv, ov).astype(np.int64)
    idx = np.frombuffer(s, '<u2', ni, oi).astype(np.int64)
    subs = []
    for i in range(nsub):
        sid, lvl, vs, vc, ist, ic = struct.unpack_from('<6H', s, osub + 48*i)
        subs.append(dict(id=sid, istart=ist + (lvl << 16), icount=ic))
    batches = []
    for i in range(nb):
        fl, pri, sh, si, gi, ci, mi, ml, tc, tci = struct.unpack_from('<BbHHHHHHHH', s, ob + 24*i)
        batches.append(dict(sub=si, mat=mi, tcount=tc, tcombo=tci, layer=ml))
    return vmap, idx, subs, batches

def default_geosets(ids, hair=1):
    show = set()
    for g in ids:
        grp, var = divmod(g, 100)
        if g == 0: show.add(g)
        elif grp == 0: (g == hair) and show.add(g)
        elif grp in (17, 35): pass
        elif grp == 32: (var == 2) and show.add(g)
        elif var == 1: show.add(g)
    return show

class GLB:
    def __init__(self): self.bin = bytearray(); self.j = dict(asset=dict(version='2.0', generator='lotc m2glb'), buffers=[], bufferViews=[], accessors=[], meshes=[], nodes=[], materials=[], textures=[], images=[], samplers=[dict(magFilter=9729, minFilter=9987)], skins=[], animations=[], scenes=[dict(nodes=[])], scene=0)
    def view(self, data, target=None):
        while len(self.bin) % 4: self.bin += b'\0'
        bv = dict(buffer=0, byteOffset=len(self.bin), byteLength=len(data))
        if target: bv['target'] = target
        self.bin += data; self.j['bufferViews'].append(bv); return len(self.j['bufferViews']) - 1
    def acc(self, a, ctype, typ, target=None, minmax=False, norm=False):
        a = np.ascontiguousarray(a)
        acc = dict(bufferView=self.view(a.tobytes(), target), componentType=ctype, count=int(a.shape[0]), type=typ)
        if norm: acc['normalized'] = True
        if minmax:
            r = a.reshape(a.shape[0], -1)
            acc['min'] = [float(x) for x in r.min(0)]; acc['max'] = [float(x) for x in r.max(0)]
        self.j['accessors'].append(acc); return len(self.j['accessors']) - 1
    def image(self, png_path):
        data = open(png_path, 'rb').read()
        self.j['images'].append(dict(bufferView=self.view(data), mimeType='image/png'))
        self.j['textures'].append(dict(source=len(self.j['images'])-1, sampler=0))
        return len(self.j['textures']) - 1
    def save(self, path):
        j = self.j; j['buffers'] = [dict(byteLength=len(self.bin))]
        for k in ('textures', 'images', 'skins', 'animations', 'materials'):
            if not j[k]: del j[k]
        js = json.dumps(j, separators=(',', ':')).encode()
        while len(js) % 4: js += b' '
        while len(self.bin) % 4: self.bin += b'\0'
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(self.bin)))
            f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js)
            f.write(struct.pack('<II', len(self.bin), 0x004E4942)); f.write(bytes(self.bin))

# HD orc male skeleton -> Mixamo bone names, so the engine's MotionRig/clips drive it like any Mixamo figure.
# Worked out from the skeleton's hierarchy, key-bone ids and positions (+X is the figure's left).
ORC_MALE_HD_MIXAMO = {
    1: 'Hips', 3: 'Spine', 9: 'Spine1', 14: 'Spine2', 24: 'Neck', 40: 'Head',
    22: 'LeftShoulder', 28: 'LeftArm', 36: 'LeftForeArm', 46: 'LeftHand',
    21: 'RightShoulder', 27: 'RightArm', 33: 'RightForeArm', 43: 'RightHand',
    13: 'LeftUpLeg', 19: 'LeftLeg', 26: 'LeftFoot', 42: 'LeftToeBase',
    12: 'RightUpLeg', 18: 'RightLeg', 25: 'RightFoot', 41: 'RightToeBase',
    103: 'LeftHandThumb1', 133: 'LeftHandThumb2', 101: 'LeftHandIndex1', 131: 'LeftHandIndex2',
    105: 'LeftHandMiddle1', 135: 'LeftHandMiddle2', 104: 'LeftHandRing1', 134: 'LeftHandRing2',
    102: 'LeftHandPinky1', 132: 'LeftHandPinky2',
    97: 'RightHandThumb1', 129: 'RightHandThumb2', 94: 'RightHandIndex1', 126: 'RightHandIndex2',
    98: 'RightHandMiddle1', 130: 'RightHandMiddle2', 95: 'RightHandRing1', 127: 'RightHandRing2',
    96: 'RightHandPinky1', 128: 'RightHandPinky2',
}

# Mixamo names from WoW's key-bone IDs. The HD character skeletons (orc, human, dwarf, gnome, goblin, troll, both
# sexes) number their main bones the same way, so one table covers them all (checked against ORC_MALE_HD_MIXAMO).
KEY_MIXAMO = {26: 'Hips', 4: 'Spine', 48: 'Spine1', 53: 'Spine2', 49: 'Neck', 6: 'Head',
              2: 'LeftShoulder', 3: 'RightShoulder', 0: 'LeftArm', 1: 'RightArm', 62: 'LeftForeArm', 61: 'RightForeArm',
              65: 'LeftHand', 64: 'RightHand', 56: 'LeftUpLeg', 55: 'RightUpLeg', 58: 'LeftLeg', 57: 'RightLeg'}
KEY_FINGERS = {17: 'LeftHandThumb', 13: 'LeftHandIndex', 14: 'LeftHandMiddle', 16: 'LeftHandRing', 15: 'LeftHandPinky',
               12: 'RightHandThumb', 8: 'RightHandIndex', 9: 'RightHandMiddle', 11: 'RightHandRing', 10: 'RightHandPinky'}

def auto_mixamo(bones):
    """bone index -> Mixamo name for an HD WoW character skeleton, or None when it isn't one."""
    first = {}
    kids = {}
    for i, b in enumerate(bones):
        if b['key'] >= 0 and b['key'] not in first: first[b['key']] = i
        kids.setdefault(b['parent'], []).append(i)
    if not all(k in first for k in (26, 4, 6, 0, 1, 2, 3, 55, 56, 57, 58, 61, 62, 64, 65)):
        return None
    out = {first[k]: n for k, n in KEY_MIXAMO.items() if k in first}
    for side, leg_key, foot_key in (('Left', 58, 59), ('Right', 57, 60)):
        leg = first[leg_key]
        fk = first.get(foot_key)
        foot = None
        if fk is not None:
            par = bones[fk]['parent']
            foot = par if par >= 0 and bones[par]['parent'] == leg else fk
        elif kids.get(leg):
            foot = kids[leg][0]
        if foot is not None:
            out[foot] = side + 'Foot'
            toe_from = fk if fk is not None and fk != foot else foot
            toes = [c for c in kids.get(toe_from, []) if c not in out]
            if toes: out[toes[0]] = side + 'ToeBase'
    for k, n in KEY_FINGERS.items():
        if k in first:
            out[first[k]] = n + '1'
            ch = kids.get(first[k], [])
            if ch: out[ch[0]] = n + '2'
    return out

def convert(m2path, skinpath, out, texmap, geosets=None, hair=1, anims=((0, 'Stand'), (4, 'Walk')), name='Orc', bone_names=None):
    M = M2(m2path); V = M.vertices(); vmap, idx, subs, batches = skin_sections(skinpath)
    tex = M.textures(); tlook = M.u16list(0x80); mats = M.materials(); bones = M.bones()
    show = set(geosets) if geosets else default_geosets(sorted({s['id'] for s in subs}), hair)
    G = GLB()
    # local vertex set used by this skin
    lv = V[vmap]
    P = cv(lv['p']); N = cv(lv['n']); UV = lv['uv'].astype(np.float32)
    W = lv['w'].astype(np.float32); W /= np.maximum(W.sum(1, keepdims=True), 1)
    J = lv['b'].astype(np.uint16)
    aP = G.acc(P, 5126, 'VEC3', 34962, minmax=True); aN = G.acc(N, 5126, 'VEC3', 34962)
    aUV = G.acc(UV, 5126, 'VEC2', 34962); aJ = G.acc(J, 5123, 'VEC4', 34962); aW = G.acc(W, 5126, 'VEC4', 34962)
    # group triangles by texture
    groups = {}
    for b in batches:
        if b['layer'] != 0: continue
        sub = subs[b['sub']]
        if sub['id'] not in show: continue
        ti = tex[tlook[b['tcombo']]] if b['tcombo'] < len(tlook) else (1, 0)
        ttype = ti[0]; ti_index = tlook[b['tcombo']]
        key = ('type', ttype) if ttype != 0 else ('fid', M.txid[ti_index] if ti_index < len(M.txid) else 0)
        blend = mats[b['mat']][1] if b['mat'] < len(mats) else 0
        groups.setdefault((key, blend), []).append(idx[sub['istart']:sub['istart']+sub['icount']])
    texcache, prims = {}, []
    for (key, blend), parts in groups.items():
        png = texmap.get(key)
        if png is None: print('skip texture', key); continue
        if png not in texcache:
            mat = dict(name=f'{key[0]}_{key[1]}', pbrMetallicRoughness=dict(baseColorTexture=dict(index=G.image(png)), metallicFactor=0.0, roughnessFactor=0.85), doubleSided=True)
            if blend >= 1: mat['alphaMode'] = 'MASK'; mat['alphaCutoff'] = 0.5
            G.j['materials'].append(mat); texcache[png] = len(G.j['materials']) - 1
        tri = np.concatenate(parts).astype(np.uint32).reshape(-1, 3)[:, ::-1].reshape(-1)
        prims.append(dict(attributes=dict(POSITION=aP, NORMAL=aN, TEXCOORD_0=aUV, JOINTS_0=aJ, WEIGHTS_0=aW), indices=G.acc(tri, 5125, 'SCALAR', 34963), material=texcache[png]))
    G.j['meshes'].append(dict(name=name, primitives=prims))
    # skeleton
    nb = len(bones); base = 0
    piv = cv(np.array([b['pivot'] for b in bones]))
    for i, b in enumerate(bones):
        rel = piv[i] - (piv[b['parent']] if b['parent'] >= 0 else 0)
        nm = ('mixamorig:' + bone_names[i]) if bone_names and i in bone_names else f'bone_{i:03d}' + (f'_k{b["key"]}' if b['key'] >= 0 else '')
        G.j['nodes'].append(dict(name=nm, translation=[float(x) for x in rel]))
    for i, b in enumerate(bones):
        if b['parent'] >= 0: G.j['nodes'][b['parent']].setdefault('children', []).append(i)
    roots = [i for i, b in enumerate(bones) if b['parent'] < 0]
    ibm = np.tile(np.eye(4, dtype=np.float32), (nb, 1, 1)); ibm[:, :3, 3] = -piv
    aIBM = G.acc(ibm.transpose(0, 2, 1).reshape(nb, 16), 5126, 'MAT4')
    G.j['skins'].append(dict(joints=list(range(nb)), inverseBindMatrices=aIBM, skeleton=roots[0]))
    mesh_node = len(G.j['nodes']); G.j['nodes'].append(dict(name=name + '_mesh', mesh=0, skin=0))
    armature = len(G.j['nodes']); G.j['nodes'].append(dict(name=name, children=roots + [mesh_node]))
    G.j['scenes'][0]['nodes'] = [armature]
    # animations
    seqs = M.sequences()
    for anim_id, aname in anims:
        si = next((i for i, s in enumerate(seqs) if s[0] == anim_id and s[1] == 0), None)
        if si is None: continue
        dur = seqs[si][2] / 1000.0
        samplers, channels = [], []
        def add(node, path, t, v):
            if t[-1] < dur:  # loop closure
                t = np.append(t, dur); v = np.vstack([v, v[:1]])
            samplers.append(dict(input=G.acc(t.astype(np.float32), 5126, 'SCALAR', minmax=True), output=G.acc(v.astype(np.float32), 5126, 'VEC4' if path == 'rotation' else 'VEC3'), interpolation='LINEAR'))
            channels.append(dict(sampler=len(samplers)-1, target=dict(node=node, path=path)))
        for i, b in enumerate(bones):
            rel = piv[i] - (piv[b['parent']] if b['parent'] >= 0 else 0)
            t, v = M.track(b['t'], 'v', si)
            if t is not None: add(i, 'translation', t, cv(v) + rel)
            t, v = M.track(b['r'], 'q', si)
            if t is not None:
                q = cq(v)
                for k in range(1, len(q)):  # keep hemisphere continuity
                    if np.dot(q[k], q[k-1]) < 0: q[k] = -q[k]
                add(i, 'rotation', t, q)
            t, v = M.track(b['s'], 'v', si)
            if t is not None: add(i, 'scale', t, cv(v))
        if channels: G.j['animations'].append(dict(name=aname, samplers=samplers, channels=channels))
    G.save(out)
    print('wrote', out, 'prims', len(prims), 'bones', nb, 'anims', [a['name'] for a in G.j.get('animations', [])])

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('m2'); ap.add_argument('skin'); ap.add_argument('out')
    ap.add_argument('--skin-tex'); ap.add_argument('--hair-tex'); ap.add_argument('--hair', type=int, default=1)
    ap.add_argument('--mixamo-names', action='store_true', help='rename the HD orc male bones to Mixamo names')
    ap.add_argument('--name', default='Orc')
    a = ap.parse_args()
    texmap = {('type', 1): a.skin_tex, ('type', 19): a.skin_tex, ('type', 6): a.hair_tex}
    convert(a.m2, a.skin, a.out, {k: v for k, v in texmap.items() if v}, hair=a.hair, name=a.name,
            bone_names=ORC_MALE_HD_MIXAMO if a.mixamo_names else None)
