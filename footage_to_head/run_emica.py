"""Run EMICA over a folder of face images; save per-image shape/expression/pose codes to an .npz."""
import sys, numpy as np, torch
sys.path.insert(0, "/home/claude/work/tools")
import emica_cpu
from inferno.datasets.ImageTestDataset import TestData
src, out = sys.argv[1], sys.argv[2]
m, conf = emica_cpu.load()
ds = TestData(src, face_detector="fan", max_detection=1)
keep = {}
names = []
for i in range(len(ds)):
    b = ds[i]
    if b is None or "image" not in b: continue
    b["image"] = b["image"].view(-1, 3, 224, 224)[:1]
    with torch.no_grad(): v = m(b, training=False, validation=False)
    if i == 0: print("keys:", sorted(k for k in v if torch.is_tensor(v[k]) and v[k].dim() == 2 and v[k].shape[0] == 1))
    for k, t in v.items():
        if torch.is_tensor(t) and t.dim() == 2 and t.shape[0] == 1 and t.shape[1] <= 400:
            keep.setdefault(k, []).append(t[0].numpy())
    names.append(b["image_name"][0] if isinstance(b["image_name"], list) else b["image_name"])
    if i % 5 == 0: print(i, "/", len(ds), flush=True)
np.savez(out, names=np.array(names), **{k: np.stack(x) for k, x in keep.items()})
print("saved", len(names))
