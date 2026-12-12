"""Minimal WDC3/WDC4/WDC5 (.db2) reader, after WoW Model Viewer's wdc3file.cpp.
Gives each record as a list of raw field values (ints; arrays as lists) plus a string lookup.
No table definitions: fields are by index, strings resolved with Table.string(rec, field).
"""
import struct

class Table:
    def __init__(self, path_or_bytes):
        b = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else open(path_or_bytes, 'rb').read()
        self.b = b
        magic = b[:4]
        p = 4 + (4 + 128 if magic == b'WDC5' else 0)
        (self.record_count, self.field_count, self.record_size, self.string_size, self.table_hash, self.layout_hash,
         self.min_id, self.max_id, self.locale, self.flags, self.id_index, self.total_fields, self.bitpacked_off,
         self.lookup_cols, fsi_size, common_size, pallet_size, nsec) = struct.unpack_from('<9IHH7I', b, p)
        p += struct.calcsize('<9IHH7I')
        secs = []
        for i in range(nsec):
            secs.append(struct.unpack_from('<Q8I', b, p)); p += 40
        p += 4 * self.field_count                     # field_structure (size, position) - not needed
        self.fsi = [struct.unpack_from('<HHIIIII', b, p + 24*i) for i in range(fsi_size // 24)]
        p += fsi_size
        pallet = b[p:p+pallet_size]; p += pallet_size
        common = b[p:p+common_size]; p += common_size
        # pallet / common blocks per field
        self.pallet = {}; off = 0
        for f, (ob, sb, add, st, v1, v2, v3) in enumerate(self.fsi):
            if st in (3, 4) and add:
                self.pallet[f] = pallet[off:off+add]; off += add
        self.common = {}; off = 0
        for f, (ob, sb, add, st, v1, v2, v3) in enumerate(self.fsi):
            if st == 2 and add:
                d = {}
                for k in range(add // 8):
                    i, v = struct.unpack_from('<II', common, off + 8*k); d[i] = v
                self.common[f] = d; off += add
        # sections
        self.records = []      # (id, bytes, global_record_pos)
        self.strings = bytearray()
        self.copies = []
        sparse = bool(self.flags & 1)
        total_rec_bytes = sum(s[2] * self.record_size for s in secs if s[0] == 0 or True)
        self._total_rec_bytes = total_rec_bytes
        rec_base = 0
        self.skipped = []
        for (tact, fo, rc, ss, ore, idls, rels, omc, cpc) in secs:
            q = fo
            if fo + rc * self.record_size + ss > len(b):   # encrypted section left out of the file (no key)
                self.skipped.append((hex(tact), rc)); rec_base += rc * self.record_size; continue
            if sparse:
                raise NotImplementedError('sparse tables not supported')
            recs = [b[q + i*self.record_size: q + (i+1)*self.record_size] for i in range(rc)]
            q += rc * self.record_size
            str_base = len(self.strings)
            self.strings += b[q:q+ss]; q += ss
            ids = list(struct.unpack_from('<%dI' % (idls // 4), b, q)) if idls else None; q += idls
            cps = [struct.unpack_from('<II', b, q + 8*k) for k in range(cpc)]; q += 8 * cpc
            # offset map entries (omc * 6) and relationship map follow; relationship gives foreign keys
            q += omc * 6
            rel = {}
            if rels:
                n, mn, mx = struct.unpack_from('<3I', b, q)
                for k in range(n):
                    fk, idx = struct.unpack_from('<II', b, q + 12 + 8*k); rel[idx] = fk
            if tact != 0 and all(r == bytes(len(r)) for r in recs[:4]):
                rec_base += rc * self.record_size
                continue  # encrypted section we can't read
            for i, r in enumerate(recs):
                rid = ids[i] if ids else self.field(r, self.id_index)
                self.records.append(dict(id=rid, raw=r, pos=rec_base + i*self.record_size, str_base=str_base, rel=rel.get(i), sec_rc=rc))
            rec_base += rc * self.record_size
            self.copies += cps
        self.by_id = {r['id']: r for r in self.records}
        for new, old in self.copies:
            if old in self.by_id:
                self.by_id[new] = dict(self.by_id[old], id=new)

    def _bits(self, raw, ob, sb):
        nbytes = (sb + (ob & 7) + 7) // 8
        v = int.from_bytes(raw[ob // 8: ob // 8 + nbytes].ljust(nbytes, b'\0'), 'little')
        return (v >> (ob & 7)) & ((1 << sb) - 1)

    def field(self, raw, f, rid=None):
        ob, sb, add, st, v1, v2, v3 = self.fsi[f]
        if st == 0:
            n = sb // 8; size = 4 if n % 4 == 0 else (n if n in (1, 2, 8) else 4)
            cnt = max(1, n // size) if size else 1
            vals = [int.from_bytes(raw[ob//8 + k*size: ob//8 + (k+1)*size], 'little') for k in range(cnt)]
            return vals[0] if cnt == 1 else vals
        if st in (1, 5):
            v = self._bits(raw, ob, sb)
            if st == 5 and v & (1 << (sb - 1)): v -= 1 << sb
            return v
        if st == 2:
            return self.common.get(f, {}).get(rid, v1)
        if st == 3:
            i = self._bits(raw, ob, sb)
            return struct.unpack_from('<I', self.pallet[f], 4*i)[0]
        if st == 4:
            i = self._bits(raw, ob, sb)
            return list(struct.unpack_from('<%dI' % v3, self.pallet[f], 4*i*v3))
        return None

    def row(self, rid):
        r = self.by_id[rid]
        return [self.field(r['raw'], f, r['id']) for f in range(len(self.fsi))]

    def rows(self):
        for r in self.records:
            yield r['id'], [self.field(r['raw'], f, r['id']) for f in range(len(self.fsi))], r

    def string(self, r, f, k=0):
        """String for field f (an inline 32-bit offset) of record dict r."""
        ob = self.fsi[f][0] // 8 + 4*k
        off = struct.unpack_from('<i', r['raw'], ob)[0]
        pos = r['pos'] + ob + off - self._total_rec_bytes
        if pos < 0 or pos >= len(self.strings): return None
        end = self.strings.find(b'\0', pos)
        return self.strings[pos:end].decode('utf8', 'replace')

    def find_string_rows(self, text):
        """Records with any string field equal to text (tries every 32-bit uncompressed field)."""
        out = []
        cands = [f for f, i in enumerate(self.fsi) if i[3] == 0 and i[1] % 32 == 0]
        for r in self.records:
            for f in cands:
                for k in range(self.fsi[f][1] // 32):
                    try:
                        if self.string(r, f, k) == text: out.append((r['id'], f, k))
                    except Exception: pass
        return out
