import ctypes, os
from casc import LIB, H, Casc
LIB.CascOpenOnlineStorage.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.POINTER(H)]
LIB.CascOpenOnlineStorage.restype = ctypes.c_bool
class CascOnline(Casc):
    """Reads Blizzard's CDN directly; only the files asked for are downloaded (cached in ./cdn_cache)."""
    def __init__(self, product='wow', region='us'):
        cache = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cdn_cache'); os.makedirs(cache, exist_ok=True)
        self.h = H()
        if not LIB.CascOpenOnlineStorage(f'{cache}*{product}*{region}'.encode(), 0, ctypes.byref(self.h)):
            raise OSError('open online storage failed %d' % LIB.GetCascError())
        self.names = {}; self.ids = {}
        for line in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'listfile.csv'), encoding='utf8', errors='replace'):
            i, _, n = line.rstrip('\r\n').partition(';')
            if i.isdigit(): self.names[int(i)] = n; self.ids[n.lower()] = int(i)
