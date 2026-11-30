"""Shape a G9 head toward measured proportions with four smooth, named moves (like Face Shaper sliders).
Moves are in centimetres at full strength; the ears and everything behind the face front are held still.
usage (module): sculpt(S9, lmk468, ear_w, amounts) -> new S9"""
import numpy as np
def sstep(x,a,b):
    t=np.clip((x-a)/(b-a),0,1); return t*t*(3-2*t)
def sculpt(S, L, ear, amt):
    S=S.copy(); P=S.copy()
    nas, sub, mth, chin = L[168], L[2], (L[13]+L[14])/2, L[152]
    eo=np.linalg.norm(L[33]-L[263]); cx=L[1][0]
    front=sstep(S[:,2], L[234][2]-1.0, L[234][2]+1.5)          # only the face's front (ahead of the ear line)
    hold=(1-np.clip(ear*3,0,1))*front
    y=S[:,1]; dx=S[:,0]-cx
    # 1. nose length: stretch the nose down from the bridge to its base (narrow column round the nose)
    col=1-sstep(np.abs(dx),1.4,2.8)
    tn=np.clip((nas[1]-y)/(nas[1]-sub[1]),0,None)
    nose=np.where(tn<=1,tn,np.maximum(0,1-(tn-1)*2.2))*col             # peaks at the base, fades over the upper lip
    # 2. lower face: everything from the nose base down moves down, easing back by the chin
    t2=sstep(nas[1]-y, nas[1]-sub[1]-0.3, nas[1]-sub[1]+0.6)            # 0 above the nose base, 1 below
    tc=sstep(mth[1]-y, 0, mth[1]-chin[1])                               # 0 at the mouth, 1 at the chin
    lower=t2*(1-amt['chin_back']*tc)*(1-sstep(nas[1]-y,(nas[1]-chin[1])+1.0,(nas[1]-chin[1])+4.0))
    # 3/4. jaw + cheek width: sides of the face pulled in, by height band
    side=sstep(np.abs(dx),1.5,eo*0.75)
    jaw=side*np.exp(-((y-L[172][1])/2.2)**2)
    cheek=side*np.exp(-((y-L[234][1])/2.0)**2)
    P[:,1]-=hold*(amt['nose']*nose + amt['lower']*lower)
    P[:,0]-=hold*np.sign(dx)*(amt['jaw']*jaw + amt['cheek']*cheek)
    return P
