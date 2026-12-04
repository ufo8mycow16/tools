#!/usr/bin/env python3
"""Read the bone tables out of n_alexandru's "G9 Pose Converter.dsa" (Daz Studio script, BSD-style licence, 2022 -
based on Richard Williams' G8F/M Pose Transfer to G9) into g9_tables.json, so daz_pose_convert.py can use them
without Daz Studio.

  python3 extract_tables.py "G9 Pose Converter.dsa" g9_tables.json

Each table maps a source figure's bone (Genesis 1, 2, 3 or 8) to its Genesis 9 bone:
  {"g8": {"lThighBend": {"to": "l_thigh", "adj": {"z": [1, 6.57]}, "black": ["y"]}, ...}, ...}
adj per axis = [a, b] meaning g9 = a * source + b; white/black = which axes this bone feeds (bend/twist pairs).
"""
import json
import re
import sys

src = open(sys.argv[1], encoding="utf-8", errors="replace").read()
out = {}
for gen in ("g1", "g2", "g3", "g8"):
    m = re.search(r"var %sBoneMap =\s*\{(.*?)\n\};" % gen, src, re.S)
    body = m.group(1)
    table = {}
    # one entry per top-level key; entries may span lines (eyes)
    starts = [(m2.start(), m2.group(1)) for m2 in re.finditer(r"^\t(\w+):", body, re.M)]
    for i, (pos, key) in enumerate(starts):
        rest = body[pos:starts[i + 1][0] if i + 1 < len(starts) else len(body)]
        rest = rest.split(":", 1)[1]
        e = {"to": re.search(r'name:\s*"([^"]+)"', rest).group(1)}
        adj = {}
        for am in re.finditer(r'name:\s*"rotation/(\w)",\s*apply:\s*function\s*\(x\)\s*\{\s*return x\s*([+*-])\s*(-?[\d.]+)\s*\}', rest):
            ax, op, num = am.group(1), am.group(2), float(am.group(3))
            if op == "*":
                adj[ax] = [num, 0.0]
            else:
                adj[ax] = [1.0, num if op == "+" else -num]
        if adj:
            e["adj"] = adj
        for word, short in (("whitelist", "white"), ("blacklist", "black")):
            wm = re.search(word + r":\s*\[([^\]]*)\]", rest)
            if wm:
                e[short] = re.findall(r'"rotation/(\w)"', wm.group(1))
        table[key] = e
    out[gen] = table
    print(gen, len(table), "bones")
out["_source"] = ("n_alexandru, G9 Pose Converter for Daz Studio (2022), https://github.com/nalexandru/Daz-Scripts - "
                  "BSD-style licence (keep this notice; free redistribution only). Tables read by extract_tables.py.")
json.dump(out, open(sys.argv[2], "w"), indent=1)
