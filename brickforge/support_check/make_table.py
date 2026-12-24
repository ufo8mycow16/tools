"""run_all.py's results -> fixed/supports.json. usage: python make_table.py out.json"""
import json, os, sys
R = json.load(open(sys.argv[1])); T = {}
for n, r in R.items():
    if r["fix"] == "turn":
        if (r["way"], r.get("tip"), r["shave"], bool(r.get("boxes"))) != ("up", None, 0, False):
            T[n] = ["t", r["way"], r.get("tip") or "", r["shave"], r.get("boxes") or []]
    elif r["fix"] == "cut":
        T[n] = ["c", r["way"], round(r["at"] / {"up": r["size"][2], "front": r["size"][1], "left": r["size"][0]}[r["way"]], 4), r.get("boxes") or []]
    elif r["fix"] == "supports":
        T[n] = ["s", r["way"], "", 0, []]
# by hand: hips cut front/back, so the halves are the same and both pins lie flat
T["3815b"] = ["c", "front", .5, []]
T.pop("3820", None)       # the hand is already made to lie flat
json.dump(T, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixed", "supports.json"), "w"), separators=(",", ":"))
print(len(T), {k: sum(v[0] == k for v in T.values()) for k in "tcs"})
