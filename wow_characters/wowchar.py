"""wowchar - build a rigged, animated .glb of any World of Warcraft NPC from the game's own data.

    python3 wowchar.py npc 277121 Blackmoore.glb          # by NPC (creature) ID
    python3 wowchar.py display 142242 Blackmoore.glb      # by CreatureDisplayInfo ID
    options: --mixamo (rename bones of supported HD bodies to Mixamo names), --no-anims, --hair N

How it works (the recipe is WoW Model Viewer's, Source/games/wow: CharDetails, CharTexture, WoWItem):
  CreatureDisplayInfo -> CreatureModelData (body .m2)
  + CreatureDisplayInfoExtra (race/sex) -> CreatureDisplayInfoOption (customization choices)
      -> ChrCustomizationElement: geosets / skin textures (ChrCustomizationMaterial -> ChrModelTextureLayer)
         / extra skinned models (ChrCustomizationSkinnedModel)
  + NpcModelItemSlotDisplayInfo (outfit) -> ItemDisplayInfo: geoset groups, body-texture pieces
      (ItemDisplayInfoMaterialRes -> ComponentTextureFileData), attached models (helm, shoulders, buckle)
      and 'collections' models skinned to the body's skeleton.
Files come from the local WoW install first if it has them (casc.py) and otherwise straight from Blizzard's
CDN (casc_online.py); every file is cached in ./files. Tables are read from ./db2 (pull_db2.py fetches them).
"""
import os, sys, io, json, struct, argparse
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import db2, m2glb

# ------------------------------------------------------------------ files
class Files:
    def __init__(self, cache=os.path.join(HERE, 'files'), local_first=True):
        self.cache = cache; os.makedirs(cache, exist_ok=True)
        self._online = None; self._local = None; self.local_first = local_first
    def local(self):
        if self._local is None:
            try:
                from casc import Casc
                self._local = Casc()
            except Exception:
                self._local = False
        return self._local
    def online(self):
        if self._online is None:
            from casc_online import CascOnline
            self._online = CascOnline()
        return self._online
    def get(self, fid):
        if not fid: return None
        p = os.path.join(self.cache, str(fid))
        if os.path.exists(p): return open(p, 'rb').read()
        d = None
        if self.local_first and self.local():
            d = self.local().read(int(fid))   # Glen's WoW Forever install: instant
        if d is None:
            d = self.online().read(int(fid))  # Blizzard's CDN (retail)
        if d is None: return None
        open(p, 'wb').write(d); return d
    def image(self, fid):
        d = self.get(fid)
        return decode_blp(d) if d else None
    def path(self, fid):
        return os.path.join(self.cache, str(fid)) if self.get(fid) is not None else None

def decode_blp(d):
    """BLP2 -> RGBA. Palettized BLPs (compression 1) are decoded here: Pillow drops their alpha plane."""
    if d[:4] == b'BLP2' and d[8] == 1:
        adepth = d[9]; w, h = struct.unpack_from('<II', d, 12)
        off = struct.unpack_from('<I', d, 20)[0]
        pal = np.frombuffer(d, np.uint8, 1024, 148).reshape(256, 4)[:, [2, 1, 0, 3]].copy()
        idx = np.frombuffer(d, np.uint8, w*h, off)
        rgba = pal[idx]
        ao = off + w*h
        if adepth == 8:   a = np.frombuffer(d, np.uint8, w*h, ao)
        elif adepth == 4: raw = np.frombuffer(d, np.uint8, (w*h + 1)//2, ao); a = np.stack([raw & 15, raw >> 4], 1).reshape(-1)[:w*h] * 17
        elif adepth == 1: raw = np.frombuffer(d, np.uint8, (w*h + 7)//8, ao); a = np.unpackbits(raw, bitorder='little')[:w*h] * 255
        else:             a = np.full(w*h, 255, np.uint8)
        rgba[:, 3] = a
        return Image.fromarray(rgba.reshape(h, w, 4), 'RGBA')
    return Image.open(io.BytesIO(d)).convert('RGBA')

# ------------------------------------------------------------------ tables
TABLES = ['creature', 'creaturedisplayinfo', 'creaturedisplayinfoextra', 'creaturemodeldata', 'creaturedisplayinfooption',
          'npcmodelitemslotdisplayinfo', 'chrcustomizationelement', 'chrcustomizationgeoset', 'chrcustomizationmaterial',
          'chrcustomizationskinnedmodel', 'chrmodeltexturelayer', 'charcomponenttexturesections', 'chrmodel', 'texturefiledata',
          'itemdisplayinfo', 'itemdisplayinfomaterialres', 'modelfiledata', 'componentmodelfiledata', 'componenttexturefiledata',
          'helmetgeosetdata', 'creaturedisplayinfogeosetdata']

class DB:
    def __init__(self, folder=os.path.join(HERE, 'db2')):
        self.t = {n: db2.Table(os.path.join(folder, n + '.db2')) for n in TABLES}
        self._idx = {}
    def row(self, table, rid):
        t = self.t[table]
        return t.row(rid) if rid in t.by_id else None
    def by_rel(self, table):
        """rows grouped by their foreign key (relationship map, or the column the reader found)."""
        if table not in self._idx:
            t = self.t[table]; idx = {}
            for r in t.records:
                idx.setdefault(r['rel'], []).append((r['id'], [t.field(r['raw'], f, r['id']) for f in range(len(t.fsi))]))
            self._idx[table] = idx
        return self._idx[table]
    def index(self, table, col):
        key = (table, col)
        if key not in self._idx:
            t = self.t[table]; idx = {}
            for r in t.records:
                idx.setdefault(t.field(r['raw'], col, r['id']), []).append(r['id'])
            for new, old in t.copies:     # copy-table rows read as their source
                if old in t.by_id:
                    idx.setdefault(t.field(t.by_id[old]['raw'], col, old), []).append(new)
            self._idx[key] = idx
        return self._idx[key]
    def tex_files(self, matres):
        return self.index('texturefiledata', 2).get(matres, [])
    def model_files(self, modelres):
        return self.index('modelfiledata', 4).get(modelres, [])

# ------------------------------------------------------------------ recipe
# NpcModelItemSlotDisplayInfo slot -> equipment slot (WoW inventory type numbers used below)
NPC_SLOT = {0: 1, 1: 3, 2: 4, 3: 5, 4: 6, 5: 7, 6: 8, 7: 9, 8: 10, 9: 16, 10: 19}

def bit_section(mask):
    if mask in (0xFFFFFFFF, -1): return None
    for i in range(32):
        if mask & (1 << i): return i
    return None

def resolve(db, display_id):
    cdi = db.row('creaturedisplayinfo', display_id)
    if cdi is None: raise SystemExit(f'display {display_id} not found')
    model_id, extra_id = cdi[1], cdi[7]
    cmd = db.row('creaturemodeldata', model_id)
    body_fid = cmd[2]
    R = dict(display=display_id, body_fid=body_fid, extra=extra_id, scale=struct.unpack('<f', struct.pack('<I', cdi[4]))[0],
             geosets={}, layers=[], skinned=[], items=[], hide_groups=set(), creature_tex=[t for t in (cdi[27] or []) if t])
    if not extra_id:
        return R
    ex = db.row('creaturedisplayinfoextra', extra_id)
    R['race'], R['sex'] = ex[1], ex[2]
    # chrmodel (texture layout) = the one whose own display uses this body
    R['layout'] = 2
    for rid, row, r in db.t['chrmodel'].rows():
        d = db.row('creaturedisplayinfo', row[4])
        if d and db.row('creaturemodeldata', d[1]) and db.row('creaturemodeldata', d[1])[2] == body_fid:
            # the texture layout column; older bodies (goblin, gnome) only fill the real layout column
            lay_ok = {x[0] for _, x, _r in db.t['charcomponenttexturesections'].rows()}
            R['layout'] = row[6] if row[6] in lay_ok and row[6] else row[5]; R['chrmodel'] = rid; break
    # --- customization choices
    choices = [row[1] for _, row in db.by_rel('creaturedisplayinfooption').get(extra_id, [])]
    R['choices'] = choices
    active = set(choices)
    elems = db.index('chrcustomizationelement', 0)
    layers = {}   # texture target -> layer row
    for rid, row, r in db.t['chrmodeltexturelayer'].rows():
        if r['rel'] == R['layout']:
            for tgt in row[7]:
                if tgt: layers[tgt] = dict(type=row[0], layer=row[1], blend=row[3], section=bit_section(row[4]))
    for ch in choices:
        for eid in elems.get(ch, []):
            e = db.row('chrcustomizationelement', eid)
            if e[1] and e[1] not in active: continue
            if e[2]:
                g = db.row('chrcustomizationgeoset', e[2]); R['geosets'][g[0]] = g[1]
            elif e[3]:
                s = db.row('chrcustomizationskinnedmodel', e[3]); R['skinned'].append(dict(fid=s[0], group=s[1], id=s[2]))
                R['geosets'][s[1]] = s[2]
            elif e[4]:
                m = db.row('chrcustomizationmaterial', e[4])
                L = layers.get(m[0])
                fids = db.tex_files(m[1])
                if L and fids:
                    R['layers'].append(dict(L, fid=fids[0], target=m[0]))
                elif m[0] == 25 and fids:
                    R['eye_tex'] = fids[0]     # the eyeballs' own picture (both eyes side by side), read through uv set 1
    # --- outfit
    for _, (idi_id, npc_slot) in db.by_rel('npcmodelitemslotdisplayinfo').get(extra_id, []):
        R['items'].append(item_recipe(db, idi_id, NPC_SLOT.get(npc_slot, npc_slot), R['race'], R['sex']))
    return R

def pick_component(db, table, fids, race, sex, pos=None):
    """WoWItem::getCustomModelId/TextureId: the file made for this race and sex (gender 2/3 = any)."""
    rows = []
    for f in fids:
        r = db.row(table, f)
        if r is None: rows.append((f, None)); continue
        rows.append((f, r))
    if len(rows) == 1: return rows[0][0]
    for want_race in (race, 0):
        best = [f for f, r in rows if r and r[2] == want_race and r[0] in (sex, 2, 3)
                and (pos is None or table != 'componentmodelfiledata' or r[3] in (pos, -1))]
        if best: return best[0]
    return rows[0][0] if rows else 0

def item_recipe(db, idi_id, slot, race, sex):
    idi = db.row('itemdisplayinfo', idi_id)
    if idi is None: return dict(display=idi_id, slot=slot, missing=True)
    models, mtex = idi[10], idi[11]
    it = dict(display=idi_id, slot=slot, geo=idi[13], attgeo=idi[14], helmvis=idi[15], models=[], body_tex=[])
    for k in range(2):
        if models[k]:
            mf = db.model_files(models[k])
            mfid = pick_component(db, 'componentmodelfiledata', mf, race, sex, pos=k if slot == 3 else None)
            if slot == 3 and len(mf) > 1:
                for f in mf:
                    r = db.row('componentmodelfiledata', f)
                    if r and r[3] == k and r[2] in (race, 0) and r[0] in (sex, 2, 3): mfid = f; break
            tf = db.tex_files(mtex[k]) if mtex[k] else []
            tfid = pick_component(db, 'componenttexturefiledata', tf, race, sex) if tf else 0
            it['models'].append(dict(index=k, fid=mfid, tex=tfid, all=mf))
    for _, (section, matres) in db.by_rel('itemdisplayinfomaterialres').get(idi_id, []):
        tf = db.tex_files(matres)
        f = pick_component(db, 'componenttexturefiledata', tf, race, sex) if tf else 0
        if f: it['body_tex'].append(dict(section=section, fid=f))
    return it

# item slot -> (geoset groups driven by GeosetGroup[i]) ; WoWItem.cpp
SLOT_GEOSETS = {1: [27, 21], 3: [26], 5: [8, 10, 13, 22, 28], 20: [8, 10, 13, 22, 28], 4: [8, 10, 13, 22, 28],
                7: [11, 9, 13], 8: [5, 20], 10: [4, 23], 16: [15], 6: [18], 19: [12]}
ATT_HELMET, ATT_SHOULDER_L, ATT_SHOULDER_R, ATT_BUCKLE = 11, 6, 5, 53
# body model FileDataID -> Mixamo bone names (bodies mapped so far)
MIXAMO_MAPS = {917116: m2glb.ORC_MALE_HD_MIXAMO}

def apply_items(R):
    geo = dict(R['geosets'])
    for it in R['items']:
        if it.get('missing'): continue
        slot = it['slot']
        groups = SLOT_GEOSETS.get(slot, [])
        for i, g in enumerate(groups):
            if slot == 8 and g == 20:     # feet: special rule
                gg = it['geo'][1]
                if gg == 0: geo[20] = 2
                elif gg > 0: geo[20] = gg
                continue
            v = it['geo'][i] if i < len(it['geo']) else 0
            if v > 0xFFFF: v = v - (1 << 32)
            geo[g] = 1 + v
    return geo

# ------------------------------------------------------------------ textures
def sections(db, layout):
    out = {}
    for rid, row, r in db.t['charcomponenttexturesections'].rows():
        if row[0] == layout: out[row[1]] = (row[2], row[3], row[4], row[5])
    W = max(x + w for x, y, w, h in out.values()); H = max(y + h for x, y, w, h in out.values())
    return out, (W, H)

def blend(dst, src, mode, x, y):
    s = np.asarray(src, np.float32) / 255.0
    h, w = s.shape[:2]
    d = dst[y:y+h, x:x+w]
    a = s[..., 3:4]
    if mode == 4:   rgb = d[..., :3] * s[..., :3]
    elif mode == 6: rgb = np.where(d[..., :3] < 0.5, 2*d[..., :3]*s[..., :3], 1 - 2*(1-d[..., :3])*(1-s[..., :3]))
    else:           rgb = s[..., :3]
    d[..., :3] = d[..., :3] * (1 - a) + rgb * a
    d[..., 3:4] = np.maximum(d[..., 3:4], a)

def compose(db, F, R, item_layers, out_dir, name):
    """One image per texture type (1 = body skin, 6 = hair ...), painted layer by layer like CharTexture."""
    secs, (W, H) = sections(db, R['layout'])
    by_type = {}
    for L in R['layers']: by_type.setdefault(L['type'], []).append(L)
    by_type.setdefault(1, [])
    paths = {}
    for ttype, Ls in by_type.items():
        Ls = sorted(Ls, key=lambda l: l['layer'])
        extra = item_layers if ttype == 1 else []
        canvas = np.zeros((H, W, 4), np.float32)
        base_done = False
        for L in Ls + extra:
            im = F.image(L['fid'])
            if im is None: continue
            sec = L.get('section')
            if sec is None or sec not in secs:
                if ttype != 1 and not base_done:   # standalone textures (hair etc.) keep their own size
                    canvas = np.asarray(im, np.float32) / 255.0; base_done = True; continue
                rect = (0, 0, canvas.shape[1], canvas.shape[0])
            else:
                rect = secs[sec]
            x, y, w, h = rect
            if not base_done and sec is None:
                canvas = np.asarray(im.resize((W, H), Image.LANCZOS), np.float32) / 255.0; base_done = True; continue
            blend(canvas, im.resize((w, h), Image.LANCZOS), L.get('blend', 1), x, y)
        img = Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), 'RGBA')
        if ttype == 1: img = img.convert('RGB')
        p = os.path.join(out_dir, f'{name}_tex{ttype}.png'); img.save(p); paths[ttype] = p
    return paths

# ------------------------------------------------------------------ models
class Part:
    """A piece of mesh in body space, skinned to body joints."""
    def __init__(self, P, N, UV, J, W, tri, png, alpha=False, name='part'):
        self.P, self.N, self.UV, self.J, self.W, self.tri, self.png, self.alpha, self.name = P, N, UV, J, W, tri, png, alpha, name

def m2_parts(M, skinpath, show, texmap, bone_map=None, offset=None, rigid_bone=None, name='part', eye_uv2=False):
    """Parts of an M2 for the shown geosets. bone_map maps this model's bones to body joints; rigid_bone puts
    everything on one body joint at 'offset' (attached items)."""
    V = M.vertices(); vmap, idx, subs, batches = m2glb.skin_sections(skinpath)
    tex = M.textures(); tlook = M.u16list(0x80); mats = M.materials()
    lv = V[vmap]
    P = m2glb.cv(lv['p']); N = m2glb.cv(lv['n']); UV = lv['uv'].astype(np.float32); UV2 = lv['uv2'].astype(np.float32)
    Wt = lv['w'].astype(np.float32); Wt /= np.maximum(Wt.sum(1, keepdims=True), 1)
    J = lv['b'].astype(np.int64)
    if rigid_bone is not None:
        P = P + offset; J = np.zeros_like(J); J[:, 0] = rigid_bone; Wt = np.zeros_like(Wt); Wt[:, 0] = 1
    elif bone_map is not None:
        J = bone_map[J]
    groups = {}
    for b in batches:
        if b['layer'] != 0: continue
        sub = subs[b['sub']]
        if show is not None and sub['id'] not in show: continue
        ti = tlook[b['tcombo']] if b['tcombo'] < len(tlook) else 0
        ttype = tex[ti][0] if ti < len(tex) else 0
        key = ('type', ttype) if ttype != 0 else ('fid', M.txid[ti] if ti < len(M.txid) else 0)
        png = texmap.get(key)
        if png is None: continue
        blend = mats[b['mat']][1] if b['mat'] < len(mats) else 0
        # HD eyeballs (texture type 19): their own eye picture (customization target 25) through uv set 1. Without one,
        # the eye painted into the skin sheet (orc bases have it) through uv set 2 - never the whole skin sheet through
        # set 1, which put a tiny face in the eyes or skin over them ('shut eyes')
        eye = ttype == 19 and eye_uv2
        groups.setdefault((png, blend >= 1, eye), []).append(idx[sub['istart']:sub['istart'] + sub['icount']])
    out = []
    for (png, alpha, eye), segs in groups.items():
        tri = np.concatenate(segs).astype(np.int64).reshape(-1, 3)[:, ::-1]
        used = np.unique(tri); remap = -np.ones(len(P), np.int64); remap[used] = np.arange(len(used))
        out.append(Part(P[used], N[used], (UV2 if eye else UV)[used], J[used].astype(np.uint16), Wt[used], remap[tri].reshape(-1).astype(np.uint32), png, alpha, name))
    return out

def attachments(M):
    return M.attachments()

def skin_of(F, m2path):
    m = open(m2path, 'rb').read(); ch = m2glb.chunks(m)
    o, n = ch['SFID']; return F.path(struct.unpack_from('<I', m, o)[0])

def crc_map(Mbody, Mpart):
    """bones of a 'collections' model -> body bones, by bone name CRC (then key bone id)."""
    bb = Mbody.bones(); pb = Mpart.bones()
    bc, pc = [b['crc'] for b in bb], [b['crc'] for b in pb]
    by_crc = {c: i for i, c in enumerate(bc) if c}
    by_key = {b['key']: i for i, b in enumerate(bb) if b['key'] >= 0}
    out = np.zeros(len(pb), np.int64)
    for i, b in enumerate(pb):
        j = by_crc.get(pc[i])
        if j is None and b['key'] >= 0: j = by_key.get(b['key'])
        if j is None:   # nearest body bone by pivot
            d = np.linalg.norm(np.array([x['pivot'] for x in bb]) - b['pivot'], axis=1); j = int(d.argmin())
        out[i] = j
    return out

# ------------------------------------------------------------------ build
def default_show(ids, chosen, sizes=None):
    """Geoset visibility: chosen group values win; otherwise WoWModel's rule (0, *01, 32xx; no 17xx/35xx)."""
    show = set()
    for g in ids:
        grp, var = divmod(g, 100)
        if grp in chosen:
            if chosen[grp] == var and (var != 0 or grp == 0): show.add(g)
            elif g == 0: show.add(g)
            continue
        if g == 0: show.add(g)
        elif grp in (17, 35): pass
        elif grp == 0: pass
        elif grp == 32 and sizes:
            face = [x for x in ids if x // 100 == 32]
            if g == max(face, key=lambda x: sizes.get(x, 0)): show.add(g)
        elif var == 1: show.add(g)
    return show

def creature_show(db, display_id, ids, hide=(), force=()):
    """Creature geosets: CreatureDisplayInfoGeosetData gives (group index, variant), group = index + 1; groups it
    doesn't list keep their *01 variant. hide = groups to switch off, force = geoset ids to switch on."""
    chosen = {row[0] + 1: row[1] for _, row in db.by_rel('creaturedisplayinfogeosetdata').get(display_id, [])}
    show = set()
    for g in ids:
        grp, var = divmod(g, 100)
        if grp in hide: continue
        if g == 0 or (grp in chosen and chosen[grp] == var) or (grp not in chosen and var == 1): show.add(g)
    for g in force:
        show = {x for x in show if x // 100 != g // 100} | {g}
    return show

def build(display_id, out, mixamo=False, anims=True, workdir=None, name=None, tex_override=None, hide_groups=(), force_geosets=()):
    db, F = DB(), Files(local_first=False)   # characters follow the retail tables, so retail files
    R = resolve(db, display_id)
    if tex_override:
        R['creature_tex'] = [t if t else (R['creature_tex'][k] if k < len(R['creature_tex']) else 0) for k, t in enumerate(tex_override)]
    name = name or os.path.splitext(os.path.basename(out))[0]
    work = workdir or os.path.join(HERE, 'build', name); os.makedirs(work, exist_ok=True)
    body_path = F.path(R['body_fid']); Mb = m2glb.M2(body_path, F.get); Mb.fid = R['body_fid']; Mb.get_file = F.get
    skin = skin_of(F, body_path)
    parts = []
    if not R['extra']:
        texmap = {('fid', f): F.path(f) and _png(F, f, work) for f in Mb.txid if f}
        for k, f in enumerate(R['creature_tex'][:3]):
            if f: texmap[('type', 11 + k)] = _png(F, f, work)
        _, _, subs, _ = m2glb.skin_sections(skin)
        show = creature_show(db, display_id, sorted({s['id'] for s in subs}), hide_groups, force_geosets)
        R['shown'] = sorted(show)
        parts += m2_parts(Mb, skin, show, texmap, name='body')
    else:
        geo = apply_items(R)
        # body-texture pieces from the outfit
        item_layers = []
        for it in R['items']:
            for bt in it.get('body_tex', []):
                item_layers.append(dict(fid=bt['fid'], section=bt['section'], layer=100 + it['slot'], blend=1))
        texs = compose(db, F, R, item_layers, work, name)
        for it in R['items']:
            if it.get('slot') == 1 and it.get('helmvis'):
                for vis in it['helmvis']:
                    for _, row in db.by_rel('helmetgeosetdata').get(vis, []):
                        if row[0] == R['race']: R['hide_groups'].add(row[1])
        _, _, subs, _ = m2glb.skin_sections(skin)
        ids = sorted({s['id'] for s in subs})
        sizes = {}
        for s in subs: sizes[s['id']] = sizes.get(s['id'], 0) + s['icount']
        show = {g for g in default_show(ids, geo, sizes) if g // 100 not in R['hide_groups'] or g == 0}
        texmap = {('type', 1): texs[1], ('type', 19): texs[1]}
        eye_png = _png(F, R['eye_tex'], work) if R.get('eye_tex') else None
        if 6 in texs: texmap[('type', 6)] = texs[6]
        for t, p in texs.items(): texmap[('type', t)] = p
        if eye_png: texmap[('type', 19)] = eye_png
        parts += m2_parts(Mb, skin, show, texmap, name='body', eye_uv2=not eye_png)
        att = attachments(Mb)
        # customization extra models (e.g. hair or beard pieces in some races)
        for s in R['skinned']:
            p = F.path(s['fid'])
            if not p: continue
            Mp = m2glb.M2(p, F.get); parts += m2_parts(Mp, skin_of(F, p), None, texmap, bone_map=crc_map(Mb, Mp), name='custom')
        # outfit models
        for it in R['items']:
            for md in it.get('models', []):
                if not md['fid']: continue
                p = F.path(md['fid'])
                if not p: print('  missing model', md['fid']); continue
                Mi = m2glb.M2(p, F.get); sk = skin_of(F, p)
                tm = dict(texmap)
                if md['tex']: tm[('type', 2)] = _png(F, md['tex'], work)
                for f in Mi.txid:
                    if f: tm[('fid', f)] = _png(F, f, work)
                slot, k = it['slot'], md['index']
                aid = {1: ATT_HELMET if k == 0 else None, 3: (ATT_SHOULDER_L if k == 0 else ATT_SHOULDER_R),
                       6: ATT_BUCKLE if k == 0 else None}.get(slot)
                if aid is not None and aid in att:
                    bone, pos = att[aid]
                    parts += m2_parts(Mi, sk, None, tm, offset=pos, rigid_bone=bone, name=f'item{slot}')
                else:   # collections model, skinned to the body skeleton
                    parts += m2_parts(Mi, sk, None, tm, bone_map=crc_map(Mb, Mi), name=f'item{slot}')
    write_glb(Mb, parts, out, name, mixamo, anims)
    json.dump({k: (sorted(v) if isinstance(v, set) else v) for k, v in R.items()}, open(os.path.join(work, 'recipe.json'), 'w'), indent=1, default=str)
    return R

def _png(F, fid, work):
    if isinstance(fid, str): return fid          # a painted texture file given with --tex
    p = os.path.join(work, f'{fid}.png')
    if not os.path.exists(p):
        im = F.image(fid)
        if im is None: return None
        im.save(p)
    return p

# WoW animation IDs (AnimationData) -> clip names the game's WowMotion asks for
WOW_ANIMS = [(0, 'Stand'), (1, 'Death'), (4, 'Walk'), (5, 'Run'), (6, 'Dead'), (11, 'ShuffleLeft'), (12, 'ShuffleRight'),
             (13, 'WalkBackwards'), (14, 'Stun'), (16, 'AttackUnarmed'), (17, 'Attack1H'), (18, 'Attack2H'),
             (25, 'ReadyUnarmed'), (26, 'Ready1H'), (27, 'Ready2H'), (60, 'EmoteTalk'), (64, 'EmoteTalkExclamation'),
             (65, 'EmoteTalkQuestion'), (66, 'EmoteBow'), (67, 'EmoteWave'), (68, 'EmoteCheer'), (70, 'EmoteLaugh'),
             (73, 'EmoteRude'), (74, 'EmoteRoar'), (75, 'EmoteKneel'), (77, 'EmoteCry'), (79, 'EmoteBeg'),
             (80, 'EmoteApplaud'), (81, 'EmoteShout'), (82, 'EmoteFlex'), (84, 'EmotePoint'), (96, 'SitGroundDown'),
             (97, 'SitGround'), (98, 'SitGroundUp'), (113, 'EmoteSalute'), (114, 'KneelStart'), (115, 'KneelLoop'),
             (116, 'KneelEnd'), (185, 'EmoteYes'), (186, 'EmoteNo')]

def write_glb(Mb, parts, out, name, mixamo, anims):
    import wowsmooth
    G = m2glb.GLB(); texcache = {}; prims = []
    smooth = os.environ.get('WOW_NO_SMOOTH') != '1'
    for pt in parts:
        # rounder shapes: one level of smoothing on solid parts (not cut-out cards like hair or the eyeballs)
        if smooth and not pt.alpha and len(pt.P) >= 300:
            pt.P, pt.N, pt.UV, pt.J, pt.W, pt.tri = wowsmooth.subdivide(pt.P, pt.N, pt.UV, pt.J, pt.W, pt.tri.reshape(-1, 3))
            pt.tri = pt.tri.reshape(-1)
        if pt.png not in texcache:
            mat = dict(name=os.path.basename(pt.png), pbrMetallicRoughness=dict(baseColorTexture=dict(index=G.image(wowsmooth.upscale_png(pt.png))), metallicFactor=0.0, roughnessFactor=0.85), doubleSided=True)
            G.j['materials'].append(mat); texcache[pt.png] = len(G.j['materials']) - 1
        mi = texcache[pt.png]
        if pt.alpha: G.j['materials'][mi]['alphaMode'] = 'MASK'; G.j['materials'][mi]['alphaCutoff'] = 0.5
        prims.append(dict(attributes=dict(POSITION=G.acc(pt.P.astype(np.float32), 5126, 'VEC3', 34962, minmax=True),
                                          NORMAL=G.acc(pt.N.astype(np.float32), 5126, 'VEC3', 34962),
                                          TEXCOORD_0=G.acc(pt.UV, 5126, 'VEC2', 34962),
                                          JOINTS_0=G.acc(pt.J, 5123, 'VEC4', 34962),
                                          WEIGHTS_0=G.acc(pt.W.astype(np.float32), 5126, 'VEC4', 34962)),
                          indices=G.acc(pt.tri, 5125, 'SCALAR', 34963), material=mi))
    G.j['meshes'].append(dict(name=name, primitives=prims))
    bones = Mb.bones(); nb = len(bones)
    names = (MIXAMO_MAPS.get(Mb.fid) or m2glb.auto_mixamo(Mb.bones())) if mixamo else None
    piv = m2glb.cv(np.array([b['pivot'] for b in bones]))
    for i, b in enumerate(bones):
        rel = piv[i] - (piv[b['parent']] if b['parent'] >= 0 else 0)
        nm = ('mixamorig:' + names[i]) if names and i in names else f'bone_{i:03d}' + (f'_k{b["key"]}' if b['key'] >= 0 else '')
        G.j['nodes'].append(dict(name=nm, translation=[float(x) for x in rel]))
    for i, b in enumerate(bones):
        if b['parent'] >= 0: G.j['nodes'][b['parent']].setdefault('children', []).append(i)
    roots = [i for i, b in enumerate(bones) if b['parent'] < 0]
    ibm = np.tile(np.eye(4, dtype=np.float32), (nb, 1, 1)); ibm[:, :3, 3] = -piv
    G.j['skins'].append(dict(joints=list(range(nb)), inverseBindMatrices=G.acc(ibm.transpose(0, 2, 1).reshape(nb, 16), 5126, 'MAT4'), skeleton=roots[0]))
    mn = len(G.j['nodes']); G.j['nodes'].append(dict(name=name + '_mesh', mesh=0, skin=0))
    an = len(G.j['nodes']); G.j['nodes'].append(dict(name=name, children=roots + [mn]))
    G.j['scenes'][0]['nodes'] = [an]
    if anims:
        seqs = Mb.sequences()
        speeds = {}
        for anim_id, aname in WOW_ANIMS:
            si = next((i for i, s in enumerate(seqs) if s[0] == anim_id and s[1] == 0), None)
            if si is None: continue
            ext = None
            if not seqs[si][4] & 0x20:      # kept in its own .anim file
                ext = Mb.anim_data(anim_id, 0, Mb.get_file) if getattr(Mb, 'get_file', None) else None
                if ext is None: continue
            speeds[aname] = [round(seqs[si][3], 4), seqs[si][2] / 1000.0]
            dur = seqs[si][2] / 1000.0; samplers, channels = [], []
            def add(node, path, t, v):
                if t[-1] < dur: t = np.append(t, dur); v = np.vstack([v, v[:1]])
                samplers.append(dict(input=G.acc(t.astype(np.float32), 5126, 'SCALAR', minmax=True), output=G.acc(v.astype(np.float32), 5126, 'VEC4' if path == 'rotation' else 'VEC3'), interpolation='LINEAR'))
                channels.append(dict(sampler=len(samplers)-1, target=dict(node=node, path=path)))
            for i, b in enumerate(bones):
                rel = piv[i] - (piv[b['parent']] if b['parent'] >= 0 else 0)
                t, v = Mb.track(b['t'], 'v', si, b['src'], ext)
                if t is not None: add(i, 'translation', t, m2glb.cv(v) + rel)
                t, v = Mb.track(b['r'], 'q', si, b['src'], ext)
                if t is not None:
                    q = m2glb.cq(v)
                    for k in range(1, len(q)):
                        if np.dot(q[k], q[k-1]) < 0: q[k] = -q[k]
                    add(i, 'rotation', t, q)
                t, v = Mb.track(b['s'], 'v', si, b['src'], ext)
                if t is not None: add(i, 'scale', t, m2glb.cv(v))
            if channels: G.j['animations'].append(dict(name=aname, samplers=samplers, channels=channels))
        # move speed (WoW units a second, at the model's own size) and length of each clip, for the game's WowMotion
        G.j['nodes'][an]['extras'] = dict(wow_anims=speeds)
    G.save(out)
    print('wrote', out, 'parts', len(parts), 'bones', nb)

def npc_display(npc_id):
    t = db2.Table(os.path.join(HERE, 'db2', 'creature.db2'))
    r = t.by_id.get(npc_id)
    if r is None: raise SystemExit(f'NPC {npc_id} is not in the client creature table')
    row = t.row(npc_id); return [d for d in row[8] if d], t.string(r, 0)

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('kind', choices=['npc', 'display']); ap.add_argument('id', type=int); ap.add_argument('out')
    ap.add_argument('--mixamo', action='store_true'); ap.add_argument('--no-anims', action='store_true')
    ap.add_argument('--tex', help='creatures: replace skin textures by file ID or PNG path, e.g. 0,my_skin.png,6937833 (0 = keep)')
    ap.add_argument('--hide', default='', help='creatures: geoset groups to switch off, e.g. 3')
    ap.add_argument('--show', default='', help='creatures: geosets to switch on, e.g. 102,601')
    a = ap.parse_args()
    if a.kind == 'npc':
        displays, nm = npc_display(a.id); print('NPC', a.id, nm, 'displays', displays); did = displays[0]
    else:
        did = a.id
    ints = lambda s: [int(x) for x in s.split(',') if x.strip()]
    texs = [(int(x) if x.strip().isdigit() else os.path.abspath(x.strip())) for x in a.tex.split(',')] if a.tex else None
    R = build(did, a.out, mixamo=a.mixamo, anims=not a.no_anims, tex_override=texs,
              hide_groups=ints(a.hide), force_geosets=ints(a.show))
    if R.get('shown'): print('shown', R['shown'])
    print('choices', R.get('choices')); print('geosets', R.get('geosets')); print('items', [(i['slot'], i['display']) for i in R['items']])
