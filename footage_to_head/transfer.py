"""T'Pau's head = T'Vora's G9 head + (EMICA T'Pau FLAME - FLAME fitted to T'Vora), face only, ears and scalp held.
usage: transfer.py <strength 0..1> <out prefix>"""
import sys, numpy as np, torch
from scipy.spatial import cKDTree
sys.path.insert(0,'/home/claude/work/tools'); import flame_fit as FF
W='/home/claude/work/g9/'; strength=float(sys.argv[1]); out=sys.argv[2]
tv=np.load(W+'tvora.npz'); S9=tv['S9']; fit=np.load(W+'tvora_flamefit.npz'); ear=np.load(W+'ear_w.npy')
codes=np.load('/home/claude/work/tpau_codes.npz'); B=codes['shapecode']
lo,hi=np.percentile(B,15,axis=0),np.percentile(B,85,axis=0)                     # trimmed mean per component
Bm=np.where((B>=lo)&(B<=hi),B,np.nan); beta_tp=np.nanmean(Bm,0)
print('frames %d, shape comps %d, spread (median per-comp std) %.3f'%(B.shape[0],B.shape[1],np.median(B.std(0))))
V_tp=FF.flame(torch.tensor(beta_tp[:300],dtype=torch.float32)).numpy()
V_tv=FF.flame(torch.tensor(fit['beta'],dtype=torch.float32)).numpy()
reg=fit['regF']
s,R,t=FF.umeyama(V_tp[reg],V_tv[reg]); V_tpa=s*V_tp@R.T+t                           # same size + pose: shape only
print('T\'Pau vs T\'Vora (FLAME, size removed): mean %.1f mm, max %.1f mm over the face'%(np.linalg.norm(V_tpa-V_tv,axis=1)[reg].mean()*1000,np.linalg.norm(V_tpa-V_tv,axis=1)[reg].max()*1000))
D=(V_tpa-V_tv)@(fit['s']*fit['R']).T                                               # into G9 centimetres
# face weight on FLAME: near the kept landmarks, fading out toward ears/scalp/neck
L0=FF.flame_lmk(torch.tensor(V_tv)).numpy()[fit['keep']]
dl,_=cKDTree(L0).query(V_tv); wF=np.clip((0.035-dl)/0.02,0,1); wF=wF*wF*(3-2*wF)
# carry onto G9 points
Wf=fit['W']; dd,nn=cKDTree(Wf).query(S9,k=6); iw=1/(dd+0.05)**2; iw/=iw.sum(1,keepdims=True)
dG=(D[nn]*iw[:,:,None]).sum(1); wG=(wF[nn]*iw).sum(1)
wd=np.clip((2.5-dd[:,0])/1.7,0,1); we=1-np.clip(ear*3,0,1)
w=wG*wd*we
kd=cKDTree(S9); _,nb=kd.query(S9,k=12); 
for _ in range(3): w=w[nb].mean(1)                                                  # soften the edge of the region
for _ in range(2): dG=dG[nb].mean(1)                                                # no fine detail rides along
w=w*(1-np.clip(ear*3,0,1))
S9new=S9+strength*w[:,None]*dG
ch=np.linalg.norm(S9new-S9,axis=1)
print('G9 points moved > 0.5 mm: %d, max %.2f cm, mean over moved %.2f cm'%((ch>0.05).sum(),ch.max(),ch[ch>0.05].mean()))
np.save(out+'_S9.npy',S9new); np.save(out+'_w.npy',w)
