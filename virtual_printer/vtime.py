"""Quick print time + grams: slice with the real Bambu Studio engine (bbs_slice) using Glen's own settings
and read the estimate it writes into the G-code. No virtual print, so it takes seconds, not minutes.
    python3 vtime.py part.stl [more.stl ...] --bambu project_settings.config [--supports] [--rotate rx,ry,rz] [--set k=v]
"""
import argparse, json, os, re, subprocess, sys, tempfile, time
from vprint import prepare, BBS_SLICE


def one(stl, sett, rot):
    name = os.path.splitext(os.path.basename(stl))[0]
    d = tempfile.mkdtemp(prefix="vtime_")
    spath = os.path.join(d, "s.json"); json.dump(sett, open(spath, "w"))
    bed = os.path.join(d, "on_bed.stl"); prepare(stl, rot, bed)
    g = os.path.join(d, name + ".gcode")
    r = subprocess.run([BBS_SLICE, bed, spath, g], capture_output=True, text=True)
    if r.returncode or not os.path.exists(g):
        return name, None, None, r.stderr[-300:]
    head = open(g).read(200000) + open(g).read()[-20000:]
    t = re.search(r"total estimated time: ([^\n;]+)", head)
    w = re.search(r"total filament weight \[g\] : ([0-9.]+)", head)
    return name, (t.group(1).strip() if t else "?"), (float(w.group(1)) if w else None), ""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stl", nargs="+"); ap.add_argument("--bambu", required=True)
    ap.add_argument("--supports", action="store_true"); ap.add_argument("--rotate", default="0,0,0")
    ap.add_argument("--set", action="append", default=[])
    a = ap.parse_args()
    sett = json.load(open(a.bambu))
    sett.update(dict(kv.split("=", 1) for kv in a.set))
    if a.supports: sett["enable_support"] = "1"
    rot = [float(v) for v in a.rotate.split(",")]
    for s in a.stl:
        t0 = time.time()
        n, t, w, err = one(s, sett, rot)
        print(f"{n:40s} {t or 'FAILED':>14s}  {('%.0f g' % w) if w else '':>7s}  ({time.time() - t0:.0f} s) {err}")
