"""Resolve Bambu Studio profile JSONs (follows the 'inherits' chain) into one flat dict."""
import json, os, glob

ROOT = os.environ.get("BBL_PROFILES", "/home/claude/bambulab/bambustudio/resources/profiles/BBL")


def _index(kind):
    idx = {}
    for f in glob.glob(os.path.join(ROOT, kind, "**", "*.json"), recursive=True):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and "name" in d:
            idx[d["name"]] = d
    return idx


_cache = {}


def resolve(kind, name):
    if kind not in _cache:
        _cache[kind] = _index(kind)
    idx = _cache[kind]
    chain = []
    n = name
    while n:
        d = idx[n]
        chain.append(d)
        n = d.get("inherits")
    out = {}
    for d in reversed(chain):
        out.update(d)
    return out


if __name__ == "__main__":
    import sys
    d = resolve(sys.argv[1], sys.argv[2])
    for k in sys.argv[3:] or sorted(d):
        print(k, "=", d.get(k))
