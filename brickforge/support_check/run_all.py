"""Works out how every shape in the library/sets catalogue prints without supports. usage: python run_all.py ldraw_lib.zip sets.db out.json [workers]"""
import json, os, re, signal, sqlite3, sys, time
from collections import Counter
from multiprocessing import Pool
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
import ldraw_core as core
import nosupport
import remesh
import overhang
L = core.Library(sys.argv[1])


def base(n):
    """Prints share the plain part's shape."""
    n = L.follow_moved(n); f = core.minifig_piece(n)
    if f:
        return f[0]
    m = re.match(r"^(.+?)(p[0-9a-z]{1,6}|d[0-9a-z]{2,4})$", n)
    return L.follow_moved(m.group(1)) if m and L.has_part(m.group(1) + ".dat") else n


def fresh():
    """Each worker needs its own open zip - a shared one gets read from two places at once."""
    global L
    L = core.Library(sys.argv[1])


def studs(n, seen=None):
    """(has studs on top, has anything that clicks onto bricks)"""
    seen = set() if seen is None else seen
    top = under = False
    for line in (L.read(n) or "").splitlines():
        t = line.split()
        if len(t) >= 15 and t[0] == "1":
            s = " ".join(t[14:]).replace("\\", "/").lower()
            if s in seen:
                continue
            seen.add(s)
            b = s.split("/")[-1]
            if re.match(r"stu[dg]|stud[23]?", b):
                hollow = re.match(r"stud(3|4|16)|stug4", b)
                top |= not hollow; under |= bool(hollow)
            else:
                a, c = studs(s, seen); top |= a; under |= c
    return top, under


def rules(n):
    """How much may be shaved off: nothing off the bottom of a brick or its studs, never more than 0.4 off anything
    that has to fit; up to 1 mm off a minifig's hat."""
    top, under = studs(n + ".dat")
    d = L.description(n).lstrip("~=_|")
    system = (top or under) and not d.startswith("Minifig") or re.match(r"(Brick|Plate|Tile|Slope|Technic|Duplo|Hinge|Turntable|Panel|Wedge|Wing|Plant Leaves)\b", d)

    def allowed(way, tip, shave):
        if not shave:
            return True
        if system and (shave > .41 or (not tip and way == "up")):
            return False
        return not (top and not tip and way == "down")
    return allowed


def late(*_):
    raise TimeoutError("took too long")


def do(n):
    t = time.time()
    signal.signal(signal.SIGALRM, late); signal.alarm(400)
    try:
        V, F, o, _ = core.part_to_mesh(L, n)
        how = ""
        if o:                                   # same shape as core.solid_part, without the slow exact sealer
            V, F = remesh.repair(V, F); how = "rebuilt"
        rec, r = overhang.best(V, F, lambda *a: nosupport.place(*a, quick=True), rules(n))
        r = dict(fix=rec[0] if rec else "ok", recipe=rec, look=r, sealed=how, size=[round(float(x), 1) for x in V.max(0) - V.min(0)])
    except Exception as e:
        r = dict(fix="error", why=repr(e)[:200])
    signal.alarm(0)
    L._text.clear()
    r["t"] = round(time.time() - t, 1)
    return n, r


if __name__ == "__main__":
    w = Counter()
    def ex(n, k, d=0):
        n = base(n); cm = None if core.minifig_piece(n) or d > 5 else L.components(n)
        if not cm:
            w[n] += k
        for s, _, m in cm or ():
            ex(s, k * m, d + 1)
    for ld, k in sqlite3.connect(sys.argv[2]).execute("select p.ld_part, sum(sp.qty) from set_parts sp join parts p on "
                                                      "p.rb_part=sp.rb_part where p.ld_part is not null group by p.ld_part"):
        ex(ld, k)
    for n, ca, d in L.load_index():
        if core.is_plain(ca, d):
            ex(n, 0)
    only = [base(x) for x in sys.argv[5:]]
    todo = only or sorted(w, key=lambda x: -w[x]); out = {}; t = time.time()
    if os.path.exists(sys.argv[3]) and not only:            # carry on where it stopped (and have another go at the hard ones)
        out = json.load(open(sys.argv[3])); out = {n: r for n, r in out.items() if r['fix'] == 'ok' or r['fix'] == 't' and rules(n)(*r['recipe'][1:4])}; todo = [n for n in todo if n not in out]
    print(len(todo), "shapes", flush=True)
    with Pool(int(sys.argv[4]) if len(sys.argv) > 4 else None, initializer=fresh, maxtasksperchild=60) as p:
        for i, (n, r) in enumerate(p.imap_unordered(do, todo), 1):
            r["used"] = w[n]; r["name"] = L.description(n); out[n] = r
            if i % 250 == 0:
                print(i, round(time.time() - t), flush=True)
                json.dump(out, open(sys.argv[3], "w"), default=float)
    json.dump(out, open(sys.argv[3], "w"), default=float)
    print("done", round(time.time() - t), Counter(r["fix"] for r in out.values()))
