"""Detect the biggest face in each frame and lay crops out on numbered contact sheets."""
import sys, glob, os, cv2, numpy as np, mediapipe as mp
src, out, start = sys.argv[1], sys.argv[2], float(sys.argv[3])   # start = seconds of frame 1
os.makedirs(out, exist_ok=True)
det = mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.5)
tiles = []
for i, p in enumerate(sorted(glob.glob(src + "/*.jpg"))):
    im = cv2.imread(p); h, w = im.shape[:2]
    r = det.process(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))
    if not r.detections: continue
    b = max(r.detections, key=lambda d: d.location_data.relative_bounding_box.width).location_data.relative_bounding_box
    if b.width * w < 70: continue          # skip small/background faces
    cx, cy, s = (b.xmin + b.width/2)*w, (b.ymin + b.height/2)*h, max(b.width*w, b.height*h)*1.4
    x0, y0 = int(max(0, cx-s/2)), int(max(0, cy-s/2)); crop = im[y0:int(cy+s/2), x0:int(cx+s/2)]
    if crop.size == 0: continue
    t = start + i; crop = cv2.resize(crop, (150, 150))
    cv2.putText(crop, "%d:%02d" % (t//60, t%60), (3, 145), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,255), 1)
    tiles.append(crop)
for k in range(0, len(tiles), 80):
    t = tiles[k:k+80] + [np.zeros((150,150,3), np.uint8)]*(80-len(tiles[k:k+80]))
    rows = [np.hstack(t[r*10:(r+1)*10]) for r in range(8)]
    cv2.imwrite(f"{out}/sheet_{k//80:02d}.jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
print(len(tiles), "faces")
