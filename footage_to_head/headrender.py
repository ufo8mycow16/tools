"""Software render of a mesh (front, orthographic, grey shading) + per-pixel face id and 3D point, for landmarking."""
import numpy as np, torch
from pytorch3d.structures import Meshes
from pytorch3d.renderer import (FoVOrthographicCameras, RasterizationSettings, MeshRasterizer)
def render(V, F, centre, half, size=768, yaw_deg=0.0):
    """V (n,3) Y-up, facing +Z. Returns rgb (size,size,3 uint8), pix_to_face, 3D points per pixel."""
    a=np.radians(yaw_deg); Ry=np.array([[np.cos(a),0,np.sin(a)],[0,1,0],[-np.sin(a),0,np.cos(a)]])
    P=(V-centre)@Ry.T/half                       # into [-1,1]
    P=P*np.array([-1,1,-1])                      # pytorch3d: +X left, +Z into screen -> camera looks at the face
    m=Meshes([torch.tensor(P,dtype=torch.float32)],[torch.tensor(F,dtype=torch.int64)])
    cam=FoVOrthographicCameras(R=torch.eye(3)[None],T=torch.tensor([[0,0,3.0]]))
    r=MeshRasterizer(cameras=cam,raster_settings=RasterizationSettings(image_size=size,faces_per_pixel=1))
    f=r(m); pf=f.pix_to_face[0,...,0].numpy(); bary=f.bary_coords[0,...,0,:].numpy()
    n=m.faces_normals_packed().numpy()
    img=np.zeros((size,size),np.float32); ok=pf>=0
    light=np.array([0.3,0.4,-1.0]); light/=np.linalg.norm(light)
    sh=np.abs(n[pf[ok]]@light); img[ok]=0.15+0.8*sh
    pts=np.full((size,size,3),np.nan); tri=F[pf[ok]]
    pts[ok]=(V[tri]*bary[ok][:,:,None]).sum(1)
    rgb=(np.stack([img*0.95,img*0.85,img*0.8],-1)*255).astype(np.uint8)
    pass
    return rgb, pf, pts
