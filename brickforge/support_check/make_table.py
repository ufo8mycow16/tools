"""run_all.py's results -> fixed/supports.json. usage: python make_table.py out.json"""
import json, os, sys
R = json.load(open(sys.argv[1]))
T = {n: r["recipe"] for n, r in R.items() if r.get("recipe")}
# by hand: hips cut front/back, so the halves are the same and both pins lie flat; the hand is already made to lie flat
T["3815b"] = ["c", "front", .5, []]
T.pop("3820", None)
json.dump(T, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixed", "supports.json"), "w"), separators=(",", ":"))
print(len(T), {k: sum(v[0] == k for v in T.values()) for k in "tcs"}, "of", len(R))
