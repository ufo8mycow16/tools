"""Fit FLAME (shape + similarity) to a Daz head: landmarks (MediaPipe ids on both) + two-way surface distance on the face."""
import numpy as np, torch
from pytorch3d.ops import knn_points
from pytorch3d.transforms import axis_angle_to_matrix
FL=np.load('/home/claude/work/g9/flame.npz')
VT=torch.tensor(FL['vt'],dtype=torch.float32); SD=torch.tensor(FL['shapedirs'][:,:,:300],dtype=torch.float32)
FF=FL['faces'].astype(np.int64); LF=FL['lmk_face'].astype(np.int64); LB=torch.tensor(FL['lmk_b'],dtype=torch.float32); LMP=FL['lmk_mp']
def flame(beta):                        # beta (k,) -> (5023,3) metres, neutral expression, zero pose
    k=beta.shape[0]; return VT + (SD[:,:,:k]*beta).sum(-1)
def flame_lmk(V):
    tri=V[torch.tensor(FF[LF])]; return (tri*LB[:,:,None]).sum(1)
def umeyama(A,B):                       # B ~ s R A + t
    ma,mb=A.mean(0),B.mean(0); A0,B0=A-ma,B-mb
    U,S,Vt=np.linalg.svd(B0.T@A0); D=np.eye(3); D[2,2]=np.sign(np.linalg.det(U@Vt))
    R=U@D@Vt; s=(S*np.diag(D)).sum()/(A0**2).sum(); return s,R,mb-s*R@ma
def region(V_lmk, V, pad_up, pad, pad_z):
    lo=V_lmk.min(0); hi=V_lmk.max(0)
    return np.where((V[:,1]>lo[1]-pad)&(V[:,1]<hi[1]+pad_up)&(np.abs(V[:,0])<np.abs(V_lmk[:,0]).max()+pad*0.3)&(V[:,2]>lo[2]-pad_z))[0]
def fit(S, lmk_mp3d, n_beta=100, iters=600, reg=2e-3, verbose=True):
    """S (n,3) target points (cm), lmk_mp3d (468,3) MediaPipe landmarks on it. Returns beta, s, R, t, region ids."""
    tgt_l=lmk_mp3d[LMP]
    V0=flame(torch.zeros(n_beta)).numpy(); L0=flame_lmk(torch.tensor(V0)).numpy()
    keep=np.isfinite(tgt_l[:,0])
    for _ in range(4):                  # robust: landmarks that fell through holes (eye sockets) are dropped
        s,R,t=umeyama(L0[keep],tgt_l[keep]); err=np.linalg.norm(s*L0@R.T+t-tgt_l,axis=1)
        keep=keep&(err<max(1.2,3*np.median(err[keep])))
    if verbose: print('landmarks kept %d/%d, median err %.2f cm'%(keep.sum(),len(keep),np.median(err[keep])))
    KEEP=torch.tensor(keep)
    if verbose: print('initial scale %.1f (cm per m)'%s)
    regS=region(lmk_mp3d,S,pad_up=s*0.035,pad=s*0.012,pad_z=s*0.03)
    regF=region(flame_lmk(torch.tensor(V0)).numpy(),V0,pad_up=0.035,pad=0.012,pad_z=0.03)
    St=torch.tensor(S[regS],dtype=torch.float32)[None]
    beta=torch.zeros(n_beta,requires_grad=True)
    aa=torch.zeros(3,requires_grad=True); tt=torch.tensor(t,dtype=torch.float32,requires_grad=True)
    ls=torch.tensor(np.log(s),dtype=torch.float32,requires_grad=True)
    R0=torch.tensor(R,dtype=torch.float32); TL=torch.tensor(tgt_l,dtype=torch.float32)
    opt=torch.optim.Adam([beta,aa,tt,ls],lr=0.02)
    for i in range(iters):
        V=flame(beta); Rm=axis_angle_to_matrix(aa)@R0; sc=torch.exp(ls)
        W=sc*(V@Rm.T)+tt
        L=sc*(flame_lmk(V)@Rm.T)+tt
        e_l=((L-TL)**2).sum(-1)[KEEP].mean()
        Wf=W[torch.tensor(regF)][None]
        d1=knn_points(Wf,St,K=1).dists.mean(); d2=knn_points(St,Wf,K=1).dists.mean()
        loss=e_l*2.0+d1+0.0*d2+reg*(beta**2).sum()*sc.detach()**2*1e-4
        opt.zero_grad(); loss.backward(); opt.step()
        if verbose and i%100==0: print(i,'lmk %.3f cm  surf %.3f / %.3f cm'%(e_l.sqrt().item(),d1.sqrt().item(),d2.sqrt().item()))
    with torch.no_grad():
        V=flame(beta); Rm=axis_angle_to_matrix(aa)@R0; sc=torch.exp(ls); W=sc*(V@Rm.T)+tt
    return dict(keep=keep, beta=beta.detach().numpy(), s=sc.item(), R=Rm.numpy(), t=tt.detach().numpy(), W=W.numpy(), regS=regS, regF=regF)
