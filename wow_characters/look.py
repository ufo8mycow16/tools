import sys, json, struct, numpy as np, io
from PIL import Image, ImageDraw
def load(path):
    b=open(path,'rb').read(); jl=struct.unpack_from('<I',b,12)[0]; j=json.loads(b[20:20+jl]); bo=20+jl+8
    def acc(i):
        a=j['accessors'][i]; bv=j['bufferViews'][a['bufferView']]
        dt={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']]; n={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}[a['type']]
        return np.frombuffer(b,dt,a['count']*n,bo+bv['byteOffset']).reshape(a['count'],n)
    out=[]
    for p in j['meshes'][0]['primitives']:
        mat=j['materials'][p['material']]; ti=mat['pbrMetallicRoughness']['baseColorTexture']['index']
        img=j['images'][j['textures'][ti]['source']]; bv=j['bufferViews'][img['bufferView']]
        im=Image.open(io.BytesIO(b[bo+bv['byteOffset']:bo+bv['byteOffset']+bv['byteLength']])).convert('RGBA')
        out.append((acc(p['attributes']['POSITION']),acc(p['attributes']['TEXCOORD_0']),acc(p['indices']).reshape(-1,3),np.asarray(im)))
    return out
def render(prims, yaw, W=500, H=700):
    img=np.full((H,W,3),40,np.uint8); zb=np.full((H,W),-1e9)
    c,s=np.cos(yaw),np.sin(yaw)
    allp=np.vstack([p[0] for p in prims]); lo,hi=allp.min(0),allp.max(0); sc=(H*0.9)/(hi[1]-lo[1]); cy=(hi[1]+lo[1])/2
    tris=[]
    for P,UV,T,tex in prims:
        x=P[:,0]*c+P[:,2]*s; z=-P[:,0]*s+P[:,2]*c
        X=W/2+x*sc; Y=H/2-(P[:,1]-cy)*sc
        th,tw=tex.shape[:2]
        for t in T:
            u=UV[t].mean(0); col=tex[int(np.clip(u[1],0,.999)*th)%th, int(np.clip(u[0],0,.999)*tw)%tw]
            if col[3]<128: continue
            tris.append((z[t].mean(), [(X[k],Y[k]) for k in t], tuple(int(v) for v in col[:3])))
    tris.sort(key=lambda r:r[0])
    im=Image.fromarray(img); d=ImageDraw.Draw(im)
    for _,pts,col in tris: d.polygon(pts, fill=col)
    return im
pr=load(sys.argv[1]); a=render(pr,0); b=render(pr,np.pi/2)
c=Image.new('RGB',(1000,700)); c.paste(a,(0,0)); c.paste(b,(500,0)); c.save(sys.argv[2])
