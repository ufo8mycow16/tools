"""Excelsior Hands - extra hands (Dec 2026). Third Moon Interactive.
Pop-ups, phone pings (KDE Connect), clipboard (wl-clipboard), direct file read/write,
windows via KWin's own scripting (list/focus/close/minimise/maximise/move/resize, wait for a window),
reading the screen as text (Tesseract OCR) and drag and drop (ydotool).
Loaded by hands.py; standard library only."""
import base64, json, os, re, shutil, subprocess, tempfile, time

_H = {}  # helpers handed over by hands.py


def _txt(s):
    return [{"type": "text", "text": s}]


def _run(cmd, inp=None, timeout=30, binary=False):
    return subprocess.run(cmd, input=inp, capture_output=True, timeout=timeout,
                          text=not binary, env=_H["env"]())


# ---------- pop-ups and phone ----------
def _phone_id():
    r = _run(["kdeconnect-cli", "-a", "--id-only"])
    ids = (r.stdout or "").split()
    return ids[0] if ids else None


def notify(a):
    msg = a["message"]
    title = a.get("title") or "Claude"
    done = []
    if a.get("screen", True):
        r = _run(["notify-send", "-a", "Excelsior Hands", "-i", "dialog-information", title, msg])
        done.append("screen" if r.returncode == 0 else "screen FAILED: " + (r.stderr or "").strip())
    if a.get("phone"):
        dev = _phone_id()
        if not dev:
            seen = (_run(["kdeconnect-cli", "-l", "--id-name-only"]).stdout or "").strip()
            done.append("phone FAILED: " + ("KDE Connect can see %s but it isn't paired - pair it in KDE Connect" % seen.split(" ", 1)[-1]
                                            if seen else "no phone reachable through KDE Connect"))
        else:
            r = _run(["kdeconnect-cli", "-d", dev, "--ping-msg", "%s: %s" % (title, msg)])
            done.append("phone" if r.returncode == 0 else "phone FAILED: " + (r.stderr or "").strip())
    return _txt("Sent to " + ", ".join(done))


# ---------- clipboard ----------
def clipboard_get(a):
    r = _run(["wl-paste", "--no-newline"])
    if r.returncode != 0:
        return _txt("Clipboard is empty (or holds something that isn't text).")
    return _txt(r.stdout)


def clipboard_set(a):
    # wl-copy forks to keep serving the clipboard, so don't wait on its output pipes
    p = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=_H["env"](), start_new_session=True)
    p.communicate(a["text"].encode("utf-8"), timeout=10)
    return _txt("Copied %d characters to the clipboard" % len(a["text"]))


# ---------- files ----------
def _path(p):
    return os.path.abspath(os.path.expanduser(p))


def read_file(a):
    p = _path(a["path"])
    if a.get("binary"):
        with open(p, "rb") as f:
            f.seek(int(a.get("offset") or 0))
            data = f.read(int(a.get("limit") or 4_000_000))
        return _txt("base64 %d bytes:\n%s" % (len(data), base64.b64encode(data).decode()))
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    start = max(0, int(a.get("offset") or 1) - 1)
    limit = int(a.get("limit") or 2000)
    chunk = lines[start:start + limit]
    body = "".join("%6d\t%s" % (start + i + 1, l) for i, l in enumerate(chunk))
    more = "" if start + limit >= len(lines) else "\n[%d more lines - use offset]" % (len(lines) - start - limit)
    return _txt("%s (%d lines)\n%s%s" % (p, len(lines), body, more))


def write_file(a):
    p = _path(a["path"])
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    if a.get("binary"):
        data = base64.b64decode(a["content"])
        mode = "ab" if a.get("append") else "wb"
    else:
        data = a["content"]
        mode = "a" if a.get("append") else "w"
    tmp = None
    if not a.get("append"):
        # write to a temp file next to it, then swap in, so a half-written file never replaces a good one
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".hands-")
        os.close(fd)
        if os.path.exists(p):
            shutil.copymode(p, tmp)
    with open(tmp or p, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        f.write(data)
    if tmp:
        os.replace(tmp, p)
    return _txt("%s %s (%d %s)" % ("Appended to" if a.get("append") else "Wrote", p, len(data),
                                    "bytes" if a.get("binary") else "characters"))


# ---------- windows (KWin scripting, built into Plasma) ----------
_KWIN_COMMON = r"""
var TAG = "%TAG%";
function out(s) { console.info(TAG + "\t" + s); }
function all() { var l = workspace.windowList ? workspace.windowList() : workspace.clientList(); var r = [];
  for (var i = 0; i < l.length; i++) { var w = l[i]; if (w.normalWindow || w.dialog) r.push(w); } return r; }
function info(w) { var g = w.frameGeometry; return JSON.stringify({id: String(w.internalId), app: String(w.resourceClass),
  title: String(w.caption), active: workspace.activeWindow === w, minimized: w.minimized,
  x: g.x, y: g.y, width: g.width, height: g.height}); }
function find(q) { q = q.toLowerCase(); var l = all();
  for (var i = 0; i < l.length; i++) if (String(l[i].internalId) === q) return l[i];
  for (var i = 0; i < l.length; i++) if (String(l[i].caption).toLowerCase().indexOf(q) >= 0) return l[i];
  for (var i = 0; i < l.length; i++) if (String(l[i].resourceClass).toLowerCase().indexOf(q) >= 0) return l[i];
  return null; }
"""


def _kwin(body):
    """Run a little KWin script and collect what it prints (KWin logs it to the user journal)."""
    tag = "HANDS-%d-%d" % (os.getpid(), int(time.time() * 1000))
    name = tag.lower()
    fd, path = tempfile.mkstemp(suffix=".js", prefix="hands-kwin-")
    with os.fdopen(fd, "w") as f:
        f.write(_KWIN_COMMON.replace("%TAG%", tag) + body)
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 2))
    try:
        r = _run(["qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", path, name])
        sid = (r.stdout or "").strip()
        if r.returncode != 0 or not sid.lstrip("-").isdigit():
            raise RuntimeError("KWin wouldn't load the script: " + (r.stderr or r.stdout).strip())
        _run(["qdbus6", "org.kde.KWin", "/Scripting/Script" + sid, "org.kde.kwin.Script.run"])
        lines = []
        for _ in range(20):
            time.sleep(0.15)
            j = _run(["journalctl", "--user", "--since", since, "--no-pager", "-o", "cat"])
            lines = [l.split(tag + "\t", 1)[1] for l in (j.stdout or "").splitlines() if tag + "\t" in l]
            if lines and lines[-1] == "END":
                break
        return [l for l in lines if l != "END"]
    finally:
        _run(["qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name])
        try:
            os.unlink(path)
        except OSError:
            pass


def _px(w):
    """KWin works in Plasma's scaled pixels; screenshots (and our clicks) are real pixels."""
    sc = _H["scale"]()
    for k in ("x", "y", "width", "height"):
        w[k] = int(round(w[k] * sc))
    return w


def _js(s):
    return json.dumps(str(s))


def list_windows(a):
    wins = [_px(json.loads(l)) for l in _kwin("var l = all(); for (var i = 0; i < l.length; i++) out(info(l[i])); out('END');")]
    if not wins:
        return _txt("No windows found.")
    rows = ["%s%s - %s  [%s]  at %d,%d size %dx%d%s" % (
        "* " if w["active"] else "  ", w["app"], w["title"], w["id"], w["x"], w["y"], w["width"], w["height"],
        "  (minimised)" if w["minimized"] else "") for w in wins]
    return _txt("Windows (* = active, positions in screenshot pixels):\n" + "\n".join(rows))


def window(a):
    q, act = a["window"], (a.get("action") or "focus").lower()
    sc = _H["scale"]()
    ops = {
        "focus": "if (w.minimized) w.minimized = false; workspace.activeWindow = w;",
        "close": "w.closeWindow();",
        "minimize": "w.minimized = true;", "minimise": "w.minimized = true;",
        "maximize": "if (w.minimized) w.minimized = false; w.setMaximize(true, true); workspace.activeWindow = w;",
        "maximise": "if (w.minimized) w.minimized = false; w.setMaximize(true, true); workspace.activeWindow = w;",
        "restore": "if (w.minimized) w.minimized = false; w.setMaximize(false, false); workspace.activeWindow = w;",
        "fullscreen": "w.fullScreen = !w.fullScreen;",
    }
    if act in ("move", "resize", "place"):
        g = "var g = w.frameGeometry; w.setMaximize(false, false); w.frameGeometry = {x: %s, y: %s, width: %s, height: %s};" % (
            ("%f" % (a["x"] / sc)) if a.get("x") is not None else "g.x",
            ("%f" % (a["y"] / sc)) if a.get("y") is not None else "g.y",
            ("%f" % (a["width"] / sc)) if a.get("width") is not None else "g.width",
            ("%f" % (a["height"] / sc)) if a.get("height") is not None else "g.height")
        ops[act] = g
    if act not in ops:
        raise RuntimeError("Unknown action %s (focus, close, minimize, maximize, restore, fullscreen, move, resize)" % act)
    res = _kwin("var w = find(%s); if (!w) out('NONE'); else { %s out(info(w)); } out('END');" % (_js(q), ops[act]))
    if not res or res[0] == "NONE":
        return _txt("No window matching '%s'. Use list_windows to see what's open." % q)
    w = _px(json.loads(res[-1]))
    return _txt("%s: %s - %s (now at %d,%d size %dx%d)" % (act, w["app"], w["title"], w["x"], w["y"], w["width"], w["height"]))


def wait_for_window(a):
    q = a["window"]
    limit = max(1, min(int(a.get("timeout") or 30), 600))
    gone = bool(a.get("gone"))
    end = time.time() + limit
    while True:
        res = _kwin("var w = find(%s); out(w ? info(w) : 'NONE'); out('END');" % _js(q))
        found = bool(res) and res[0] != "NONE"
        if found != gone:
            if gone:
                return _txt("'%s' has closed." % q)
            w = _px(json.loads(res[0]))
            if a.get("focus"):
                window({"window": w["id"], "action": "focus"})
            return _txt("Found: %s - %s at %d,%d size %dx%d" % (w["app"], w["title"], w["x"], w["y"], w["width"], w["height"]))
        if time.time() > end:
            return _txt("Gave up after %ds: '%s' %s." % (limit, q, "is still open" if gone else "never appeared"))
        time.sleep(0.5)


# ---------- reading the screen ----------
def _shot_png():
    d = tempfile.mkdtemp(prefix="hands-ocr-")
    png = os.path.join(d, "shot.png")
    _run(["spectacle", "-b", "-n", "-f", "-o", png], timeout=30)
    for _ in range(20):
        if os.path.exists(png) and os.path.getsize(png) > 0:
            return d, png
        time.sleep(0.25)
    shutil.rmtree(d, ignore_errors=True)
    raise RuntimeError("Couldn't take a screenshot to read")


def _ocr(a):
    d, png = _shot_png()
    try:
        x0 = y0 = 0
        src = png
        reg = a.get("region")
        if reg and shutil.which("convert"):
            x0, y0, rw, rh = [int(v) for v in reg]
            src = os.path.join(d, "crop.png")
            _run(["convert", png, "-crop", "%dx%d+%d+%d" % (rw, rh, x0, y0), "+repage", src])
        r = _run(["tesseract", src, "-", "--psm", "11", "tsv"], timeout=120)
        words = []
        for line in (r.stdout or "").splitlines()[1:]:
            c = line.split("\t")
            if len(c) < 12 or not c[11].strip():
                continue
            try:
                conf = float(c[10])
            except ValueError:
                continue
            if conf < 40:
                continue
            l, t, w, h = (int(c[6]), int(c[7]), int(c[8]), int(c[9]))
            words.append({"text": c[11].strip(), "x": l + x0, "y": t + y0, "w": w, "h": h,
                          "block": (c[2], c[3], c[4])})
        return words
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _lines(words):
    groups = {}
    for w in words:
        groups.setdefault(w["block"], []).append(w)
    out = []
    for ws in groups.values():
        ws.sort(key=lambda w: w["x"])
        x1 = min(w["x"] for w in ws); y1 = min(w["y"] for w in ws)
        x2 = max(w["x"] + w["w"] for w in ws); y2 = max(w["y"] + w["h"] for w in ws)
        out.append({"text": " ".join(w["text"] for w in ws), "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2,
                    "words": ws})
    out.sort(key=lambda l: (l["cy"] // 12, l["cx"]))
    return out


def read_screen(a):
    lines = _lines(_ocr(a))
    want = (a.get("find") or "").strip().lower()
    if want:
        hits = []
        for l in lines:
            if want in l["text"].lower():
                # aim at the matching words themselves, not the whole line
                ws = l["words"]; tw = [w["text"].lower() for w in ws]
                first = want.split()[0]
                i = next((k for k, t in enumerate(tw) if first in t), 0)
                j = min(len(ws), i + len(want.split()))
                x1 = ws[i]["x"]; x2 = ws[j - 1]["x"] + ws[j - 1]["w"]
                y1 = min(w["y"] for w in ws[i:j]); y2 = max(w["y"] + w["h"] for w in ws[i:j])
                hits.append("'%s' at %d,%d   (line: %s)" % (want, (x1 + x2) // 2, (y1 + y2) // 2, l["text"]))
        if not hits:
            return _txt("Couldn't see '%s' on screen." % want)
        return _txt("Found (click points in screenshot pixels):\n" + "\n".join(hits))
    if not lines:
        return _txt("No readable text on screen.")
    return _txt("Text on screen (centre x,y in screenshot pixels):\n" +
                "\n".join("%5d,%-5d %s" % (l["cx"], l["cy"], l["text"]) for l in lines))


def click_text(a):
    lines = _lines(_ocr(a))
    want = a["text"].strip().lower()
    n = max(1, int(a.get("occurrence") or 1))
    hits = []
    for l in lines:
        if want in l["text"].lower():
            ws = l["words"]; tw = [w["text"].lower() for w in ws]
            first = want.split()[0]
            i = next((k for k, t in enumerate(tw) if first in t), 0)
            j = min(len(ws), i + len(want.split()))
            x1 = ws[i]["x"]; x2 = ws[j - 1]["x"] + ws[j - 1]["w"]
            y1 = min(w["y"] for w in ws[i:j]); y2 = max(w["y"] + w["h"] for w in ws[i:j])
            hits.append(((x1 + x2) // 2, (y1 + y2) // 2, l["text"]))
    if len(hits) < n:
        return _txt("Couldn't see '%s' on screen%s." % (a["text"], "" if not hits else " %d times" % n))
    x, y, line = hits[n - 1]
    _H["click"]({"x": x, "y": y, "button": a.get("button"), "double": a.get("double")})
    return _txt("Clicked '%s' at %d,%d (line: %s)" % (a["text"], x, y, line))


# ---------- drag and drop ----------
def drag(a):
    sc = _H["scale"]()
    ydo = _H["ydo"]
    _H["move"](a["from_x"], a["from_y"])
    ydo("click", "0x40")  # left button down
    time.sleep(0.15)
    dx = (a["to_x"] - a["from_x"]) / sc
    dy = (a["to_y"] - a["from_y"]) / sc
    steps = 12
    done_x = done_y = 0
    for k in range(1, steps + 1):
        tx, ty = int(round(dx * k / steps)), int(round(dy * k / steps))
        ydo("mousemove", "-x", tx - done_x, "-y", ty - done_y)
        done_x, done_y = tx, ty
        time.sleep(0.03)
    time.sleep(0.2)
    ydo("click", "0x80")  # left button up
    return _txt("Dragged from %d,%d to %d,%d" % (a["from_x"], a["from_y"], a["to_x"], a["to_y"]))


TOOLS = [
    {"name": "notify",
     "description": "Pop a notification up on Glen's screen, and/or ping his phone (KDE Connect) - e.g. when a long job finishes. phone=true to send to the phone; screen=false to skip the desktop pop-up.",
     "inputSchema": {"type": "object", "properties": {
         "message": {"type": "string"}, "title": {"type": "string"},
         "phone": {"type": "boolean"}, "screen": {"type": "boolean"}}, "required": ["message"]}},
    {"name": "clipboard_get", "description": "Read the text on Glen's clipboard.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "clipboard_set", "description": "Put text on Glen's clipboard, ready for him to paste.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "read_file",
     "description": "Read a file on Glen's computer directly. Text: numbered lines, offset (first line, 1-based) and limit (default 2000 lines). binary=true returns base64 (offset/limit in bytes).",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer"},
         "binary": {"type": "boolean"}}, "required": ["path"]}},
    {"name": "write_file",
     "description": "Write a file on Glen's computer directly (creates folders; safe swap-in so a failed write never leaves a half file). append=true adds to the end. binary=true means content is base64.",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string"}, "content": {"type": "string"},
         "append": {"type": "boolean"}, "binary": {"type": "boolean"}}, "required": ["path", "content"]}},
    {"name": "list_windows",
     "description": "List the open windows: app, title, id, which is active, position and size (screenshot pixels).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "window",
     "description": "Do something to a window found by part of its title, its app name, or its id: action = focus (default), close, minimize, maximize, restore, fullscreen, move (x,y), resize (width,height). Positions/sizes in screenshot pixels.",
     "inputSchema": {"type": "object", "properties": {
         "window": {"type": "string"}, "action": {"type": "string"},
         "x": {"type": "integer"}, "y": {"type": "integer"},
         "width": {"type": "integer"}, "height": {"type": "integer"}}, "required": ["window"]}},
    {"name": "wait_for_window",
     "description": "Wait until a window (part of its title or app name) opens - or closes, with gone=true - before carrying on. timeout in seconds (default 30). focus=true brings it to the front when it appears.",
     "inputSchema": {"type": "object", "properties": {
         "window": {"type": "string"}, "timeout": {"type": "integer"},
         "gone": {"type": "boolean"}, "focus": {"type": "boolean"}}, "required": ["window"]}},
    {"name": "read_screen",
     "description": "Read the text on Glen's screen (OCR), with the centre x,y of each line in screenshot pixels. find='some words' returns just where those words are. region=[x,y,width,height] reads only part of the screen.",
     "inputSchema": {"type": "object", "properties": {
         "find": {"type": "string"},
         "region": {"type": "array", "items": {"type": "integer"}}}}},
    {"name": "click_text",
     "description": "Find some words on screen (OCR) and click them. occurrence=2 for the second match; button/double as for click; region=[x,y,width,height] to search only part of the screen.",
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string"}, "occurrence": {"type": "integer"},
         "button": {"type": "string"}, "double": {"type": "boolean"},
         "region": {"type": "array", "items": {"type": "integer"}}}, "required": ["text"]}},
    {"name": "drag",
     "description": "Drag and drop with the left mouse button from from_x,from_y to to_x,to_y (screenshot pixels).",
     "inputSchema": {"type": "object", "properties": {
         "from_x": {"type": "integer"}, "from_y": {"type": "integer"},
         "to_x": {"type": "integer"}, "to_y": {"type": "integer"}},
         "required": ["from_x", "from_y", "to_x", "to_y"]}},
]

HANDLERS = {"notify": notify, "clipboard_get": clipboard_get, "clipboard_set": clipboard_set,
            "read_file": read_file, "write_file": write_file, "list_windows": list_windows,
            "window": window, "wait_for_window": wait_for_window, "read_screen": read_screen,
            "click_text": click_text, "drag": drag}


def install(tools, handlers, env, ydo, move, scale, click):
    _H.update(env=env, ydo=ydo, move=move, scale=scale, click=click)
    have = {t["name"] for t in tools}
    tools.extend(t for t in TOOLS if t["name"] not in have)
    handlers.update(HANDLERS)
