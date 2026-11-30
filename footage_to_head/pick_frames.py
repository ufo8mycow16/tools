"""Score face crops for frontalness, closed mouth and sharpness; pick the best spread over the shots."""
import sys, glob, os, json, shutil, cv2, numpy as np, mediapipe as mp
src, dst, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
fm = mp.solutions.face_mesh.FaceMesh(static_image_mode=True, refine_landmarks=True, max_num_faces=1)
rows = []
for p in sorted(glob.glob(src + "/*.png")):
    im = cv2.imread(p); h, w = im.shape[:2]
    r = fm.process(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))
    if not r.multi_face_landmarks: continue
    L = np.array([[l.x*w, l.y*h, l.z*w] for l in r.multi_face_landmarks[0].landmark])
    eo_r, eo_l, nose = L[33], L[263], L[1]
    eye_d = np.linalg.norm(eo_l[:2]-eo_r[:2])
    yaw = ((nose[0]-eo_r[0]) - (eo_l[0]-nose[0])) / eye_d            # 0 = frontal
    roll = np.degrees(np.arctan2(eo_l[1]-eo_r[1], eo_l[0]-eo_r[0]))
    face_h = np.linalg.norm(L[10][:2]-L[152][:2])
    pitch = (np.linalg.norm(L[1][:2]-L[168][:2]) / face_h)              # nose length ratio, compare to median
    mouth = np.linalg.norm(L[13][:2]-L[14][:2]) / face_h                 # lip gap
    x0,y0 = L[:,:2].min(0).astype(int); x1,y1 = L[:,:2].max(0).astype(int)
    g = cv2.cvtColor(im[max(0,y0):y1, max(0,x0):x1], cv2.COLOR_BGR2GRAY)
    sharp = cv2.Laplacian(g, cv2.CV_64F).var()
    t = float(os.path.basename(p)[1:-4])
    rows.append(dict(p=p, t=t, yaw=float(yaw), roll=float(roll), pitch=float(pitch), mouth=float(mouth), sharp=float(sharp), size=float(face_h)))
P = np.median([r["pitch"] for r in rows])
for r in rows:
    r["score"] = abs(r["yaw"])*4 + abs(r["pitch"]-P)*8 + r["mouth"]*25 + abs(r["roll"])/40 - min(r["sharp"],300)/600
good = [r for r in rows if abs(r["yaw"]) < 0.18 and r["mouth"] < 0.03 and abs(r["roll"]) < 12]
good.sort(key=lambda r: r["score"])
# spread: at most 3 frames per 3-second window so no single shot dominates
picked, per = [], {}
for r in good:
    k = int(r["t"] // 3)
    if per.get(k, 0) >= 3: continue
    per[k] = per.get(k, 0) + 1; picked.append(r)
    if len(picked) >= n: break
os.makedirs(dst, exist_ok=True)
for r in picked: shutil.copy(r["p"], dst)
json.dump(rows, open("frame_scores.json", "w"))
print(len(rows), "scored,", len(good), "pass filters,", len(picked), "picked from", len(per), "windows")
