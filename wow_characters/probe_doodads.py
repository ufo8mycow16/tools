import sys, struct, numpy as np, csv
sys.argv=['x']; import wowworld as W
F=W.Files()
names={}
for row in csv.reader(open('listfile.csv'),delimiter=';'):
    if len(row)>=2: names[int(row[0])]=row[1]
cell=W.world_to_g(2230.56,118.124,83.05)
w,m=W.placements(F,'hillsbradpast',None,near=(2230.56,118.124,200))
for pl in w:
    M=W.placed_matrix(pl)
    if np.linalg.norm(M[:3,3]-cell)>300: continue
    root=F.get(pl['fid']); C={t:(o,n) for t,o,n in W.chunks(root)}
    if 'MODS' not in C: continue
    o,n=C['MODS']; sets=[struct.unpack_from('<20sIII',root,o+32*k) for k in range(n//32)]
    modi=list(struct.unpack_from('<%dI'%(C['MODI'][1]//4),root,C['MODI'][0])) if 'MODI' in C else []
    o,n=C['MODD']
    print('WMO',pl['fid'],names.get(pl['fid']),'placed set',pl['set'],'sets:',[s[0].split(b'\0')[0].decode() for s in sets])
    for si,(nm,first,cnt,_) in enumerate(sets):
        for k in range(first,first+cnt):
            ni=struct.unpack_from('<I',root,o+40*k)[0]&0xFFFFFF
            pos=np.array(struct.unpack_from('<3f',root,o+40*k+4))
            gp=M[:3,:3]@(pos@W.L2G.T)/1+M[:3,3]
            d=np.linalg.norm((gp-cell)[[0,2]]); dy=gp[1]-cell[1]
            if d<14 and abs(dy)<6:
                f=modi[ni] if ni<len(modi) else 0
                print(f'  set{si} d={d:.1f} dy={dy:.1f}',f,names.get(f,'?').split('/')[-1])
