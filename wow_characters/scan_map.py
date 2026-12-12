import sys, os, struct, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from casc import Casc
from wowworld import chunks, MAPMID
c = Casc()
mapname = sys.argv[1]
names = {}
for line in open('listfile.csv', encoding='utf8', errors='replace'):
    i, _, n = line.rstrip('\r\n').partition(';')
    if i.isdigit(): names[int(i)] = n
out = []
for n, i in c.ids.items():
    m = re.fullmatch(rf'world/maps/{mapname}/{mapname}_(\d+)_(\d+)_obj0\.adt', n)
    if not m: continue
    d = c.read(i)
    if not d: continue
    for t, o, ln in chunks(d):
        if t == 'MODF':
            for k in range(ln // 64):
                nid, uid = struct.unpack_from('<II', d, o + 64*k); pos = struct.unpack_from('<3f', d, o + 64*k + 8)
                out.append((uid, nid, names.get(nid, '?'), round(MAPMID - pos[2], 1), round(MAPMID - pos[0], 1), round(pos[1], 1)))
seen = {}
for r in out: seen.setdefault(r[0], r)
json.dump(list(seen.values()), open(f'sets/{mapname}_wmos.json', 'w'))
print(mapname, len(seen), 'buildings')
