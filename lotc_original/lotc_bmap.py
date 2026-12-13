"""Warcraft Adventures BMAP -> PNG. Python port of the bitmap/LZSS/CTBL readers in Silureth's wa-orcbook
(MIT/Apache-2.0, crates/wa-gfx). python3 lotc_bmap.py room.rsc out_folder [name_or_id ...]"""
import sys, os, struct
sys.path.insert(0, os.path.expanduser('~/Documents/Lord of the Clans/Research/Tools'))
import lbrc
from PIL import Image

def lzss(src, limit):
    out = bytearray(); pos = 0; word = 0; left = 0
    def bit():
        nonlocal word, left, pos
        if left == 0:
            word = src[pos] | src[pos + 1] << 8; pos += 2; left = 16
        left -= 1; b = word & 1; word >>= 1; return b
    while True:
        if bit():
            out.append(src[pos]); pos += 1
        else:
            if not bit():
                hi = bit(); lo = bit()
                length = (hi << 1 | lo) + 2; dist = src[pos] + 1; pos += 1
            else:
                b0 = src[pos]; b1 = src[pos + 1]; pos += 2
                dist = ((b1 & 0xF8) << 5 | b0) + 1
                if b1 & 7 == 0:
                    n = src[pos]; pos += 1
                    if n == 0: return out
                    length = n
                else:
                    length = (b1 & 7) + 2
            start = len(out) - dist
            for i in range(length): out.append(out[start + i])
        if len(out) > limit: raise ValueError('too long')

def decode(b):
    method, flags, h, w, size = b[0], b[1], *struct.unpack_from('<HHI', b, 2)
    data = b[10:]
    if method == 0: px = bytes(data[:w * h])
    elif method == 5: px = bytes(lzss(data, w * h))
    else: raise ValueError('sprite/other method %d' % method)
    rows = [px[r * w:(r + 1) * w] for r in range(h)][::-1]
    return w, h, b''.join(rows)

if __name__ == '__main__':
    L = lbrc.Lib(sys.argv[1]); out = sys.argv[2]; want = sys.argv[3:]
    names, _ = lbrc.parse_names(L)
    pal = None
    for e in L.entries:
        if e[0] == 'CTBL':
            d = L.data(e); n = struct.unpack_from('<H', d, 0)[0]; pal = list(d[2:2 + n * 3])
    for e in L.entries:
        if e[0] != 'BMAP': continue
        nm = names.get(('BMAP', e[1] & 0xffff), str(e[1] & 0xffff))
        if want and nm not in want and str(e[1] & 0xffff) not in want: continue
        b = L.data(e)
        if b[0] not in (0, 5): continue
        try: w, h, px = decode(b)
        except Exception as ex: print('fail', nm, ex); continue
        im = Image.frombytes('P', (w, h), px); im.putpalette(pal + [0] * (768 - len(pal)))
        p = os.path.join(out, f'{nm}.png'); im.convert('RGB').save(p); print('wrote', p, w, h)
