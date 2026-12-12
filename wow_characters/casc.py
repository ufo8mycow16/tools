import ctypes, os, sys
LIB = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build', 'libcasc.so'))
# Glen's Windows WoW folder as seen from his Kubuntu side; set WOW_DIR to point elsewhere
WOW = os.environ.get('WOW_DIR', '/run/media/glend/40D01413D0141230/Games/World of Warcraft')
H = ctypes.c_void_p
LIB.CascOpenStorage.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.POINTER(H)]
LIB.CascOpenStorage.restype = ctypes.c_bool
LIB.CascOpenFile.argtypes = [H, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(H)]
LIB.CascOpenFile.restype = ctypes.c_bool
LIB.CascGetFileSize.argtypes = [H, ctypes.POINTER(ctypes.c_uint)]
LIB.CascGetFileSize.restype = ctypes.c_uint
LIB.CascReadFile.argtypes = [H, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint)]
LIB.CascReadFile.restype = ctypes.c_bool
LIB.CascCloseFile.argtypes = [H]
LIB.GetCascError.restype = ctypes.c_uint
class Casc:
    def __init__(self, path=WOW, product=os.environ.get('WOW_PRODUCT', 'wowf')):
        self.h = H()
        if not LIB.CascOpenStorage(f'{path}*{product}'.encode(), 0, ctypes.byref(self.h)):
            raise OSError('open storage failed %d' % LIB.GetCascError())
        self.names = {}; self.ids = {}
        lf = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'listfile.csv')
        for line in open(lf, encoding='utf8', errors='replace'):
            i, _, n = line.rstrip('\n').partition(';')
            if i.isdigit(): self.names[int(i)] = n; self.ids[n.lower()] = int(i)
    def read(self, f):
        fid = f if isinstance(f, int) else self.ids[f.lower().replace('\\', '/')]
        fh = H()
        if not LIB.CascOpenFile(self.h, ctypes.c_void_p(fid), 0, 3, ctypes.byref(fh)):  # 3 = open by FileDataID
            return None
        try:
            hi = ctypes.c_uint(0); n = LIB.CascGetFileSize(fh, ctypes.byref(hi))
            buf = ctypes.create_string_buffer(n); got = ctypes.c_uint(0)
            ok = LIB.CascReadFile(fh, buf, n, ctypes.byref(got))
            return buf.raw[:got.value] if ok else None
        finally:
            LIB.CascCloseFile(fh)
