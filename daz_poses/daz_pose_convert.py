#!/usr/bin/env python3
"""Daz pose / animation presets (.duf) from one Genesis generation to another - no Daz Studio needed.

Glen, 4 Dec 2026: his Daz library has pose and animation packs made for Genesis 1, 2, 3, 8 and 9. The games (Vulcan
Fury, Unreleased) read Genesis 8 bone names (core/characters/motion/DazPose.gd and tools/anim/daz_anim_convert.gd -
every clip goes through a Genesis 8 figure onto the Mixamo skeleton, so it plays on G8 AND G9 people alike). This turns
any of those packs into Genesis 8 presets (or Genesis 9 ones with --to g9).

The bone tables are n_alexandru's "G9 Pose Converter" for Daz Studio (Glen sent it as a .rar) - every older bone matched
to its Genesis 9 bone, plus the small corrections each generation needs (Genesis 1/2 stand in a T-pose, so their arms,
hands and fingers get fixed amounts; Genesis 8's thighs sit 6.57 degrees and its feet 3 degrees differently from
Genesis 9's). They're read into g9_tables.json by extract_tables.py. Going TO Genesis 8, everything passes through
Genesis 9 and back: source -> G9 with the source's table, then G9 -> G8 with the Genesis 8 table turned round.

Genesis 8 has a bend AND a twist bone for each upper arm, forearm and thigh; Genesis 9 has one bone. Across, the twist
axis (x for arms, y for thighs) goes to/from the Twist bone and the other two to/from the Bend bone.

What comes across: every bone rotation and the hip's position, at every key (animations keep their timing).
What doesn't (counted and printed): scale, and the pose-control dials (pCTRL... "Hand Fist" etc. - the games' pose
reader ignores those on Genesis 8 presets too, so a pose that curls the fingers only by dial will have open hands),
face-rig bones Genesis 8 doesn't have.

Partial presets (a hand pose, a head turn) only change what they key. A WHOLE-BODY preset (20+ bones) also gets the
rest-pose corrections on bones it leaves at zero, so e.g. a Genesis 9 pose that never keys the feet still puts the
Genesis 8 feet where the Genesis 9 ones were.

  python3 daz_pose_convert.py IN [OUT] [--from g1|g2|g3|g8|g9] [--to g8|g9]
    IN = one .duf, or a folder (every .duf under it, folders kept); OUT defaults to IN's name + "_g8" / "_g9".
    --no-hip-move leaves out the hip's position (keeps its turn) - for poses made to sit on something (a horse, a
    chair) whose numbers place the figure against that prop when the game seats the figure itself.
    --from is worked out from the file (bone names + any "Genesis N" in it); give it when a file can't tell
    (Genesis 3 and 8 use the same bone names, as do Genesis 1 and 2).
"""
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TABLES = json.load(open(os.path.join(HERE, "g9_tables.json")))
GENS = ("g1", "g2", "g3", "g8", "g9")
WHOLE_BODY = 20       # bones keyed: a whole-body preset (gets the rest-pose corrections on unkeyed bones)


def load(path):
    b = open(path, "rb").read()
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    text = b.decode("utf-8", errors="replace")
    return json.loads(text), text


# ---------- the bone maps ----------

def _allows(entry, axis):
    if "white" in entry and axis not in entry["white"]:
        return False
    if "black" in entry and axis in entry["black"]:
        return False
    return True


def to_g9(gen, bone, axis):
    """(g9 bone, a, b) for a source bone's rotation axis: g9 = a * value + b. None if it has no Genesis 9 partner."""
    if gen == "g9":
        return (bone, 1.0, 0.0)
    e = TABLES[gen].get(bone)
    if e is None or not _allows(e, axis):
        return None
    a, b = e.get("adj", {}).get(axis, [1.0, 0.0])
    return (e["to"], a, b)


_G8_FROM_G9 = {}
for _k, _e in TABLES["g8"].items():
    _G8_FROM_G9.setdefault(_e["to"], []).append((_k, _e))


def g9_to_g8(bone, axis):
    """(g8 bone, a, b) for a Genesis 9 bone's rotation axis: g8 = a * value + b (the Genesis 8 table turned round)."""
    for k, e in _G8_FROM_G9.get(bone, []):
        if _allows(e, axis):
            a, b = e.get("adj", {}).get(axis, [1.0, 0.0])
            return (k, 1.0 / a, -b / a)
    return None


def route(src, dst, bone, axis):
    """(target bone, a, b): target value = a * source value + b, or None."""
    if src == dst:
        return (bone, 1.0, 0.0)
    r = to_g9(src, bone, axis)
    if r is None or dst == "g9":
        return r
    if dst != "g8":
        raise SystemExit("--to must be g8 or g9")
    nb, a1, b1 = r
    r2 = g9_to_g8(nb, axis)
    if r2 is None:
        return None
    tb, a2, b2 = r2
    return (tb, a2 * a1, a2 * b1 + b2)


def rename_bone(src, dst, bone):
    """Target name for a bone's non-rotation channels (the hip's translation): the bone its x rotation goes to."""
    for ax in "xyz":
        r = route(src, dst, bone, ax)
        if r:
            return r[0]
    return None


# ---------- reading / writing presets ----------

URL = re.compile(r"^(?P<head>[^@]*@selection)(?P<path>[^:]*):\?(?P<prop>\w+)/(?P<axis>\w)(?P<tail>.*)$")
# scene-subset style: lShin:/data/DAZ%203D/Genesis%208/Male/Genesis8Male.dsf#lShin?rotation/x/value
SUBSET = re.compile(r"^(?P<node>[^:/]+):(?P<file>/data/[^#?]*\.dsf)#(?P<asset>[^?]+)\?(?P<prop>\w+)/(?P<axis>\w)(?P<tail>.*)$")
FIGURE_FILE = re.compile(r"Genesis(%20| )?[12389]?[^/]*\.dsf$|/Genesis(%20| )?[12389]/", re.I)


class Ch:
    """One channel's bone/property/axis and how to write it back under another bone name."""
    def __init__(self, bone, prop, axis, kind, m):
        self.bone, self.prop, self.axis, self.kind, self.m = bone, prop, axis, kind, m

    def url(self, bone):
        m = self.m
        if self.kind == "subset":        # written back in the plain style the games' pose reader understands
            return "name://@selection/%s:?%s/%s%s" % (bone, self.prop, self.axis, m.group("tail"))
        parts = m.group("path").split("/")
        if bone:
            if parts and parts[-1]:
                parts[-1] = bone
            else:
                parts = ["", bone]
        return "%s%s:?%s/%s%s" % (m.group("head"), "/".join(parts), self.prop, self.axis, m.group("tail"))


def parse(url):
    """A channel, or None for a dial (pose control) - or ("other", why) for a prop / second figure in a subset."""
    m = SUBSET.match(url)
    if m:
        f = m.group("file")
        if not FIGURE_FILE.search(f):
            return ("other", "prop")
        node = m.group("node").replace("%20", " ")   # the bone's real name (the part after # is Daz's old asset id)
        if re.search(r"-\d+$", node):
            return ("other", "second figure")       # a second copy of the figure: its bones are lShin-1, hip-1 ...
        if node.startswith("Genesis"):
            return ("other", "figure root")
        return Ch(node, m.group("prop"), m.group("axis"), "subset", m)
    if "#" in url:
        return None
    m = URL.match(url)
    if not m:
        return None
    parts = [p for p in m.group("path").split("/") if p]
    return Ch(parts[-1] if parts else "", m.group("prop"), m.group("axis"), "selection", m)


def hints(text):
    """Generation numbers the file (or its name) mentions: 'Genesis 8', 'Genesis%208', 'G8M', 'G3F'..."""
    text = text.replace("%20", " ")
    found = re.findall(r"Genesis[ _]?([12389])(?![0-9])|(?<![A-Za-z0-9])G([12389])(?:M|F|Male|Female)?(?![A-Za-z0-9])", text)
    return {a or b for a, b in found}


def detect(doc, text):
    bones = set()
    for an in doc.get("scene", {}).get("animations", []):
        p = parse(an.get("url", ""))
        if isinstance(p, Ch):
            bones.add(p.bone)
    hint = hints(text)
    if any(b.startswith(("l_", "r_")) for b in bones) or "spine1" in bones:
        return "g9"
    if bones & {"lShldrBend", "lForearmBend", "lThighBend", "abdomenLower", "chestLower"}:
        if "3" in hint and "8" not in hint:
            return "g3"
        if "8" in hint:
            return "g8"
        return None                        # Genesis 3 or 8: same names, nothing in the file says which
    if bones & {"lShldr", "lForeArm", "lThigh", "abdomen", "chest"}:
        if "2" in hint and "1" not in hint:
            return "g2"
        if "1" in hint and "2" not in hint:
            return "g1"
        return None
    return None


def convert_doc(doc, src, dst, keep_hip_move=True):
    anims = doc.get("scene", {}).get("animations", [])
    out, dropped = [], {"scale": 0, "dial": 0, "no partner": 0, "prop": 0, "second figure": 0, "figure root": 0}
    keyed = set()
    for an in anims:
        p = parse(an.get("url", ""))
        if p is None:
            dropped["dial"] += 1
            continue
        if isinstance(p, tuple):
            dropped[p[1]] += 1
            continue
        if p.prop == "scale":
            dropped["scale"] += 1
            continue
        if p.bone == "":                   # the figure itself (root)
            out.append(an)
            continue
        if p.prop == "rotation":
            r = route(src, dst, p.bone, p.axis)
            if r is None:
                dropped["no partner"] += 1
                continue
            tb, a, b = r
            keys = [[k[0], round(a * float(k[1]) + b, 5)] + list(k[2:]) for k in an["keys"]]
            keyed.add((tb, p.axis))
            out.append(dict(an, url=p.url(tb), keys=keys))
        elif p.prop == "translation":
            if not keep_hip_move:
                dropped["hip move"] = dropped.get("hip move", 0) + 1
                continue
            if p.kind == "subset" and p.bone != "hip":
                continue                   # subsets store every bone's (zero) position - only the hip's matters
            tb = rename_bone(src, dst, p.bone)
            if tb is None:
                dropped["no partner"] += 1
                continue
            out.append(dict(an, url=p.url(tb)))
    # whole-body presets: rest-pose corrections on bones the preset left at zero
    bones_keyed = {b for b, _ in keyed}
    added = 0
    if len(bones_keyed) >= WHOLE_BODY and src != dst:
        names = TABLES["g8"].keys() if src in ("g8", "g3") else TABLES["g1"].keys() if src in ("g1", "g2") else \
            [e["to"] for e in TABLES["g8"].values()]
        seen = set()
        for bone in names:
            for ax in "xyz":
                r = route(src, dst, bone, ax)
                if r is None or abs(r[2]) < 1e-6 or (r[0], ax) in keyed or (r[0], ax) in seen:
                    continue
                seen.add((r[0], ax))
                out.append({"url": "name://@selection/%s:?rotation/%s/value" % (r[0], ax),
                            "keys": [[0, round(r[2], 5)]]})
                added += 1
    doc = dict(doc)
    doc["scene"] = dict(doc.get("scene", {}), animations=out)
    info = dict(doc.get("asset_info", {}))
    info["contributor"] = {"author": "tools/daz_poses/daz_pose_convert.py (%s -> %s)" % (src.upper(), dst.upper())}
    doc["asset_info"] = info
    return doc, dropped, added, len(bones_keyed)


def convert_file(src_path, dst_path, gen, dst, keep_hip_move=True):
    doc, text = load(src_path)
    g = gen or detect(doc, text + " " + os.path.basename(src_path))
    if g is None:
        print("SKIPPED (can't tell the generation - give --from):", src_path)
        return False
    new, dropped, added, n = convert_doc(doc, g, dst, keep_hip_move)
    os.makedirs(os.path.dirname(os.path.abspath(dst_path)), exist_ok=True)
    with open(dst_path, "w") as f:
        json.dump(new, f, indent=1)
    lost = ", ".join("%d %s" % (v, k) for k, v in dropped.items() if v)
    print("%s -> %s: %s, %d bones%s%s" % (os.path.basename(src_path), dst.upper(), g.upper(), n,
                                          ", %d rest corrections" % added if added else "",
                                          " (left out: %s)" % lost if lost else ""))
    return True


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = dict(zip(sys.argv[1::1], sys.argv[2::1]))
    gen = opts.get("--from")
    dst = opts.get("--to", "g8")
    keep = "--no-hip-move" not in sys.argv
    if gen and gen not in GENS:
        raise SystemExit("--from must be one of " + ", ".join(GENS))
    args = [a for a in args if a not in (gen, dst)]
    src = args[0]
    out = args[1] if len(args) > 1 else src.rstrip("/\\") + "_" + dst
    if os.path.isdir(src):
        n = ok = 0
        for root, _, files in os.walk(src):
            for fn in sorted(files):
                if fn.lower().endswith(".duf"):
                    rel = os.path.relpath(os.path.join(root, fn), src)
                    n += 1
                    ok += convert_file(os.path.join(root, fn), os.path.join(out, rel), gen, dst, keep)
        print("%d of %d presets converted into %s" % (ok, n, out))
    else:
        if out.endswith("_" + dst):
            out = os.path.splitext(src)[0] + "_" + dst + ".duf"
        convert_file(src, out, gen, dst, keep)


if __name__ == "__main__":
    main()
