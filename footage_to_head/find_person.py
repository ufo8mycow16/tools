"""Find every frame showing one person: detect faces, embed with FaceNet, compare to reference times.
Usage: find_person.py frames_dir fps start_seconds out.json ref_time1 ref_time2 ...  (times like 28:14)"""
import sys, glob, json, cv2, numpy as np, torch, mediapipe as mp
from facenet_pytorch import InceptionResnetV1
src, fps, start, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
refs = [int(t.split(":")[0])*60 + float(t.split(":")[1]) for t in sys.argv[5:]]
det = mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.5)
net = InceptionResnetV1(pretrained="vggface2").eval()
files = sorted(glob.glob(src + "/*.jpg")); rows = []
def crop(im, b):
    h, w = im.shape[:2]; cx, cy = (b.xmin+b.width/2)*w, (b.ymin+b.height/2)*h; s = max(b.width*w, b.height*h)*1.3
    c = im[int(max(0,cy-s/2)):int(cy+s/2), int(max(0,cx-s/2)):int(cx+s/2)]
    return None if c.size == 0 else cv2.resize(cv2.cvtColor(c, cv2.COLOR_BGR2RGB), (160,160))
batch, meta = [], []
for i, p in enumerate(files):
    im = cv2.imread(p); r = det.process(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))
    for d in (r.detections or []):
        b = d.location_data.relative_bounding_box
        if b.width*im.shape[1] < 90: continue
        c = crop(im, b)
        if c is None: continue
        batch.append(c); meta.append((p, start + i/fps, [b.xmin,b.ymin,b.width,b.height]))
X = torch.tensor(np.stack(batch)).permute(0,3,1,2).float()/127.5 - 1
with torch.no_grad(): E = torch.cat([net(X[k:k+64]) for k in range(0, len(X), 64)]).numpy()
ref_idx = [min(range(len(meta)), key=lambda j: abs(meta[j][1]-t)) for t in refs]
R = E[ref_idx].mean(0); R /= np.linalg.norm(R)
for (p, t, b), e in zip(meta, E):
    rows.append({"file": p, "t": round(t,2), "box": b, "sim": float(e @ R)})
json.dump(rows, open(out, "w"))
sims = np.array([r["sim"] for r in rows]); print(len(rows), "faces; sim hist:", np.histogram(sims, bins=[-1,0.3,0.4,0.5,0.6,0.7,0.8,1])[0])
