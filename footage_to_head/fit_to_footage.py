"""Refine EMICA's identity against the footage itself: FLAME landmarks (MediaPipe ids), turned per frame and projected
(orthographic, per-frame scale+shift solved exactly), matched to MediaPipe's 2D landmarks on every chosen frame.
Prior keeps the shape near EMICA's. usage: fit_to_footage.py <frames dir> <codes.npz> <prior weight> <out .npy>"""
import sys, glob, os, numpy as np, torch, cv2, mediapipe as mp
sys.path.insert(0,'/home/claude/work/tools'); import flame_fit as FF
from pytorch3d.transforms import axis_angle_to_matrix
src,codes,prior,out=sys.argv[1],sys.argv[2],float(sys.argv[3]),sys.argv[4]
c=np.load(codes); files=sorted(glob.glob(os.path.join(src,'*.png'))); assert len(files)==len(c['shapecode'])
fm=mp.solutions.face_mesh.FaceMesh(static_image_mode=True,max_num_faces=1)
L2,keep=[],[]
for i,f in enumerate(files):
    im=cv2.cvtColor(cv2.imread(f),cv2.COLOR_BGR2RGB); r=fm.process(im)
    if not r.multi_face_landmarks: continue
    L=np.array([[l.x*im.shape[1],l.y*im.shape[0]] for l in r.multi_face_landmarks[0].landmark])
    L2.append(L[FF.LMP]); keep.append(i)
L2=torch.tensor(np.stack(L2),dtype=torch.float32); keep=np.array(keep); N=len(keep)
print('frames with landmarks',N)
b_em=c['shapecode']; lo,hi=np.percentile(b_em,15,0),np.percentile(b_em,85,0)
b0=torch.tensor(np.nanmean(np.where((b_em>=lo)&(b_em<=hi),b_em,np.nan),0),dtype=torch.float32)
EXP=torch.tensor(FF.FL['shapedirs'][:,:,300:400],dtype=torch.float32); ex=torch.tensor(c['expcode'][keep],dtype=torch.float32)
beta=b0.clone().requires_grad_(True)
rot=torch.tensor(c['globalpose'][keep],dtype=torch.float32).clone().requires_grad_(True)
flip=torch.tensor([1.,-1.])                                   # FLAME y up -> image y down
opt=torch.optim.Adam([beta,rot],lr=0.01)
def project(beta,rot):
    V=FF.flame(beta)[None]+(EXP[None]*ex[:,None,None,:]).sum(-1)            # per-frame expression from EMICA
    tri=V[:,torch.tensor(FF.FF[FF.LF])]; L3=(tri*FF.LB[None,:,:,None]).sum(2)
    P=torch.einsum('fij,fnj->fni',axis_angle_to_matrix(rot),L3)[...,:2]*flip
    # exact per-frame scale+shift to the image landmarks
    Pm=P-P.mean(1,keepdim=True); Tm=L2-L2.mean(1,keepdim=True)
    s=(Pm*Tm).sum((1,2))/(Pm**2).sum((1,2))
    return s[:,None,None]*Pm+L2.mean(1,keepdim=True), s
for it in range(1500):
    Q,s=project(beta,rot)
    e=((Q-L2)**2).sum(-1); w=1/(1+e.detach()/ (e.detach().median()*9))  # soft down-weight of bad landmarks
    eye=torch.norm(L2[:,FF.LMP.tolist().index(33)]-L2[:,FF.LMP.tolist().index(263)],dim=-1)  # normalise by eye distance
    loss=((e*w).mean(1)/eye**2).mean()+prior*((beta-b0)**2).mean()*1e-3
    opt.zero_grad(); loss.backward(); opt.step()
    if it%300==0: print(it,'landmark error %.2f%% of eye distance'%(100*((e.mean(1).sqrt())/eye).mean().item()))
Q0,_=project(b0,rot.detach())
print('EMICA alone: %.2f%%   refined: %.2f%%'%(100*((((Q0-L2)**2).sum(-1).mean(1).sqrt())/eye).mean().item(), 100*((((Q-L2)**2).sum(-1).mean(1).sqrt())/eye).mean().item()))
np.save(out,beta.detach().numpy()); print('shape change from EMICA: %.2f (EMICA norm %.2f)'%(torch.norm(beta-b0).item(),torch.norm(b0).item()))
