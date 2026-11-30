"""Loads EMICA on a CPU-only machine (model files were saved on CUDA)."""
import torch
_orig_load = torch.load
def _cpu_load(*a, **k):
    k["map_location"] = torch.device("cpu")
    return _orig_load(*a, **k)
torch.load = _cpu_load
torch.Tensor.cuda = lambda self, *a, **k: self
torch.nn.Module.cuda = lambda self, *a, **k: self

# The checkpoint carries texture tables (unused: shape only) and lacks two
# harmless buffers this code version adds. Load leniently but report anything
# beyond those four, so a real mismatch can't slip through.
_HARMLESS = {"shape_model.flame.transl", "renderer.render.background_color",
             "shape_model.flametex.texture_mean", "shape_model.flametex.texture_basis"}
_orig_lsd = torch.nn.Module.load_state_dict
def _lenient(self, sd, strict=True, *a, **k):
    r = _orig_lsd(self, sd, strict=False, *a, **k)
    extra = [x for x in list(r.missing_keys) + list(r.unexpected_keys) if x not in _HARMLESS]
    if strict and extra:
        raise RuntimeError("Unexpected state_dict mismatch: %s" % extra[:20])
    return r
torch.nn.Module.load_state_dict = _lenient

import face_alignment
_fa_init = face_alignment.FaceAlignment.__init__
def _fa_cpu(self, *a, **k):
    k["device"] = "cpu"
    return _fa_init(self, *a, **k)
face_alignment.FaceAlignment.__init__ = _fa_cpu

MODELS = "/home/claude/inferno/assets/FaceReconstruction/models"
NAME = "EMICA-CVT_flame2020_notexture"

def load():
    from inferno_apps.FaceReconstruction.utils.load import load_model
    m, conf = load_model(MODELS, NAME)
    m.eval()
    return m, conf
