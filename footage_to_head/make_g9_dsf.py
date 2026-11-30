"""New G9 head points -> a Genesis 9 head shape .dsf for g8_head_swap.py (points + joint centres), like sarek_build/to_g9.py.
usage: make_g9_dsf.py <new S9 .npy> <template fbx (the current character)> <id> <out .dsf>"""
import sys, json, numpy as np
sys.path[:0]=['/home/claude/vulcan-fury/tools/crew','/home/claude/vulcan-fury/tools/crew/likeness']
from scipy.spatial import cKDTree
from bindbody import bp
from g9_build_character import load
S9new=np.load(sys.argv[1]); src=sys.argv[2]; mid=sys.argv[3]; out=sys.argv[4]
tv=np.load('/home/claude/work/g9/tvora.npz'); S9,B9=tv['S9'],tv['B9']
base=load('/home/claude/vulcan-fury/assets/models/characters/_source/daz_packs/genesis9_base/Base/Genesis9.dsf')
bcen={n['id']:np.array([cc['value'] for cc in n['center_point']]) for n in base['node_library'] if 'center_point' in n}
bind=bp(src,b'Genesis9_BindPose'); change=S9new-S9
lo=0.845*S9[:,1].max(); kd=cKDTree(S9); moves={}
for b,cb0 in bcen.items():
    if b not in bind: continue
    cb=np.asarray(bind[b],float)
    if cb[1]<lo-4: continue
    k=24 if b.endswith('_eye') else 12
    d,nn=kd.query(cb,k=k); ww=1/(d+0.5)**2; ww/=ww.sum(); loc=(change[nn]*ww[:,None]).sum(0)
    moves[b]=(cb+loc)-cb0
D=S9new-B9; idx=np.where(np.abs(D).max(1)>1e-4)[0]
def formula(b,ax,k): return {"output":f"{b}:#{b}?center_point/{ax}","operations":[{"op":"push","url":f"Genesis9:#{mid}?value"},{"op":"push","val":float(k)},{"op":"mult"}]}
dsf={"file_version":"0.6.0.0","asset_info":{"id":f"/data/ThirdMoon/{mid}/{mid}.dsf","type":"modifier"},
 "modifier_library":[{"id":mid,"name":mid,"parent":"/data/DAZ%203D/Genesis%209/Base/Genesis9.dsf#Genesis9","channel":{"id":"value","type":"float","value":0,"min":0,"max":1},
 "formulas":[formula(b,ax,m[i]) for b,m in moves.items() for i,ax in enumerate('xyz') if abs(m[i])>1e-4],
 "morph":{"vertex_count":len(B9),"deltas":{"count":len(idx),"values":[[int(i)]+[round(float(v),5) for v in D[i]] for i in idx]}}}]}
json.dump(dsf,open(out,'w')); print('wrote',out,len(idx),'points',len(moves),'joints; max head change %.2f cm'%np.linalg.norm(change,axis=1).max())
print('bind pose bones found:',len(bind),' eye moves:',{b:np.round(moves[b]-(np.asarray(bind[b])-bcen[b]),2).tolist() for b in moves if b.endswith('_eye')})
