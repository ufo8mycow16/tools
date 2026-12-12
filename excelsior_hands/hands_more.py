"""Excelsior Hands - more hands (Dec 2026). Third Moon Interactive.
Phone (KDE Connect): status, notifications, texts, send a file, send a text, ring it.
Media (MPRIS via playerctl) and system volume (wpctl). Wait for words on screen (OCR).
Talking (Gemma's Chatterbox voice service on 127.0.0.1:7870, spd-say as backup).
Short screen recordings (fast screenshots stitched by ffmpeg).
Loaded by hands.py after hands_extra.py; standard library + PyGObject (python3-gi, part of Kubuntu)."""
import datetime, json, os, shutil, subprocess, tempfile, time, urllib.request

_H = {}


def _txt(s):
    return [{"type": "text", "text": s}]


def _run(cmd, timeout=30, inp=None):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=inp, env=_H["env"]())


# ---------- phone (KDE Connect over D-Bus) ----------
_KDC = "org.kde.kdeconnect"


def _bus():
    env = _H["env"]()
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = env.get("DBUS_SESSION_BUS_ADDRESS", os.environ.get("DBUS_SESSION_BUS_ADDRESS", ""))
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def _call(path, iface, method, args=None, sig=None):
    from gi.repository import GLib
    bus = _bus()
    params = GLib.Variant(sig, args) if sig else None
    r = bus.call_sync(_KDC, path, iface, method, params, None, 0, 15000, None)
    return r.unpack() if r is not None else None


def _props(path, iface):
    return _call(path, "org.freedesktop.DBus.Properties", "GetAll", (iface,), "(s)")[0]


def _phone():
    """The first paired, reachable phone (not a computer)."""
    ids = _call("/modules/kdeconnect", "org.kde.kdeconnect.daemon", "devices", (True, True), "(bb)")[0]
    best = None
    for i in ids:
        p = _props("/modules/kdeconnect/devices/" + i, "org.kde.kdeconnect.device")
        if p.get("type") in ("phone", "smartphone", "tablet"):
            return i, p.get("name", i)
        best = best or (i, p.get("name", i))
    if best:
        return best
    raise RuntimeError("No paired phone is reachable through KDE Connect right now (is it on the same Wi-Fi with KDE Connect open?)")


def phone_status(a):
    pid, name = _phone()
    d = "/modules/kdeconnect/devices/" + pid
    out = [name]
    try:
        b = _props(d + "/battery", "org.kde.kdeconnect.device.battery")
        out.append("battery %s%%%s" % (b.get("charge"), " (charging)" if b.get("isCharging") else ""))
    except Exception:
        pass
    try:
        c = _props(d + "/connectivity_report", "org.kde.kdeconnect.device.connectivity_report")
        if c.get("cellularNetworkType"):
            out.append("signal %s/4 on %s" % (c.get("cellularNetworkStrength"), c.get("cellularNetworkType")))
    except Exception:
        pass
    return _txt(", ".join(out))


def phone_notifications(a):
    pid, name = _phone()
    d = "/modules/kdeconnect/devices/" + pid + "/notifications"
    ids = _call(d, "org.kde.kdeconnect.device.notifications", "activeNotifications")[0]
    rows = []
    for n in ids:
        try:
            p = _props(d + "/" + n, "org.kde.kdeconnect.device.notifications.notification")
        except Exception:
            continue
        rows.append("[%s] %s - %s" % (p.get("appName", "?"), p.get("title", ""), (p.get("text") or p.get("ticker") or "").replace("\n", " ")[:200]))
    return _txt("%s: %d notification%s\n%s" % (name, len(rows), "" if len(rows) == 1 else "s", "\n".join(rows)) if rows
                else "%s has no notifications showing." % name)


def phone_texts(a):
    pid, name = _phone()
    d = "/modules/kdeconnect/devices/" + pid
    _call(d, "org.kde.kdeconnect.device.conversations", "requestAllConversationThreads")
    time.sleep(3)
    convs = _call(d, "org.kde.kdeconnect.device.conversations", "activeConversations")[0]
    msgs = []
    for c in convs:
        # (eventField, body, [(address,)], date ms, type 1=received 2=sent, read, threadID, uID, subID, attachments)
        try:
            body, addrs, date, kind, read = c[1], c[2], c[3], c[4], c[5]
        except Exception:
            continue
        who = ", ".join(x[0] for x in addrs)
        msgs.append((date, who, kind, read, body))
    msgs.sort(reverse=True)
    want = (a.get("contact") or "").replace(" ", "")
    if want:
        msgs = [m for m in msgs if want in m[1].replace(" ", "")]
    n = max(1, min(int(a.get("count") or 10), 50))
    rows = ["%s  %s %s%s: %s" % (datetime.datetime.fromtimestamp(m[0] / 1000).strftime("%d %b %H:%M"),
                                 "to" if m[2] == 2 else "from", m[1], "" if m[3] or m[2] == 2 else " (unread)",
                                 m[4].replace("\n", " ")[:300]) for m in msgs[:n]]
    return _txt("Latest message in each conversation on %s:\n%s" % (name, "\n".join(rows)) if rows else "No texts found.")


def phone_send_text(a):
    pid, name = _phone()
    r = _run(["kdeconnect-cli", "-d", pid, "--send-sms", a["message"], "--destination", a["number"]])
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "kdeconnect-cli failed")
    return _txt("Text sent from %s to %s" % (name, a["number"]))


def phone_send_file(a):
    pid, name = _phone()
    p = os.path.abspath(os.path.expanduser(a["path"]))
    if not os.path.exists(p):
        raise RuntimeError("No such file: " + p)
    r = _run(["kdeconnect-cli", "-d", pid, "--share", p], timeout=60)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "kdeconnect-cli failed")
    return _txt("Sent %s to %s (it lands in the phone's Downloads)" % (os.path.basename(p), name))


def phone_ring(a):
    pid, name = _phone()
    r = _run(["kdeconnect-cli", "-d", pid, "--ring"])
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "kdeconnect-cli failed")
    return _txt("Ringing %s" % name)


# ---------- media and volume ----------
def media(a):
    act = (a.get("action") or "status").lower().replace("-", "_").replace(" ", "_")
    player = a.get("player")
    base = ["playerctl"]
    if player:
        names = [n for n in (_run(["playerctl", "-l"]).stdout or "").split() if player.lower() in n.lower()]
        if not names:
            raise RuntimeError("No player matching '%s' is running" % player)
        base += ["-p", names[0]]
    if act == "status":
        r = _run(["playerctl", "-a", "metadata", "--format",
                  "{{playerName}}: {{status}} - {{artist}} - {{title}}  [{{duration(position)}}/{{duration(mpris:length)}}]"])
        vol = (_run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]).stdout or "").strip()
        return _txt(((r.stdout or "").strip() or "Nothing is playing.") + "\nSystem " + vol.lower())
    if act == "volume":
        lvl = a.get("level")
        if lvl is None:
            raise RuntimeError("Give level (0-100) for volume")
        lvl = max(0, min(int(lvl), 150))
        if player:
            r = _run(base + ["volume", "%.2f" % (lvl / 100.0)])
        else:
            r = _run(["wpctl", "set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SINK@", "%d%%" % lvl])
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip())
        return _txt("%s volume set to %d%%" % (player or "System", lvl))
    if act in ("mute", "unmute", "toggle_mute"):
        flag = {"mute": "1", "unmute": "0", "toggle_mute": "toggle"}[act]
        _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", flag])
        return _txt("Sound " + {"1": "muted", "0": "unmuted", "toggle": "mute toggled"}[flag])
    cmds = {"play": "play", "pause": "pause", "play_pause": "play-pause", "toggle": "play-pause",
            "next": "next", "skip": "next", "previous": "previous", "back": "previous", "stop": "stop"}
    if act not in cmds:
        raise RuntimeError("Unknown action %s (status, play, pause, play_pause, next, previous, stop, volume, mute, unmute)" % act)
    r = _run(base + [cmds[act]])
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "Nothing to control")
    time.sleep(0.6)
    now = (_run(base + ["metadata", "--format", "{{status}} - {{artist}} - {{title}}"]).stdout or "").strip()
    return _txt("%s. Now: %s" % (act.replace("_", "/"), now))


# ---------- waiting for words on screen ----------
def wait_for_text(a):
    want = a["text"].strip().lower()
    gone = bool(a.get("gone"))
    limit = max(1, min(int(a.get("timeout") or 60), 1800))
    every = max(1.0, float(a.get("every") or 2))
    end = time.time() + limit
    while True:
        res = _H["read_screen"]({"find": want, "region": a.get("region")})[0]["text"]
        seen = res.startswith("Found")
        if seen != gone:
            return _txt(("'%s' has gone from the screen." % a["text"]) if gone else res)
        if time.time() > end:
            return _txt("Gave up after %ds: '%s' %s." % (limit, a["text"], "is still on screen" if gone else "never appeared"))
        time.sleep(every)


# ---------- talking ----------
def _chunks(text, size=500):
    import re
    parts, cur = [], ""
    for s in re.split(r"(?<=[.!?])\s+", text.strip()):
        while len(s) > size:
            parts.append(s[:size]); s = s[size:]
        if len(cur) + len(s) + 1 > size and cur:
            parts.append(cur); cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        parts.append(cur)
    return parts


def speak(a):
    text = a["text"]
    player = shutil.which("pw-play") or shutil.which("paplay")
    used = "Tiffany's voice"
    try:
        with urllib.request.urlopen("http://127.0.0.1:7870/health", timeout=3) as r:
            json.load(r)
        group = "hands-%d" % int(time.time() * 1000)
        d = tempfile.mkdtemp(prefix="hands-say-")
        try:
            for i, chunk in enumerate(_chunks(text)):
                req = urllib.request.Request("http://127.0.0.1:7870/speak",
                                             data=json.dumps({"text": chunk, "group": group}).encode(),
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    wav = r.read()
                f = os.path.join(d, "%03d.wav" % i)
                with open(f, "wb") as fh:
                    fh.write(wav)
                _run([player, f], timeout=300)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    except Exception as e:
        used = "the plain backup voice (Tiffany's voice service isn't answering: %s)" % type(e).__name__
        _run(["spd-say", "-w", text], timeout=300)
    return _txt("Said it out loud in %s." % used)


# ---------- screen recordings ----------
def record_screen(a):
    secs = max(1, min(int(a.get("seconds") or 10), 60))
    outdir = os.path.expanduser("~/Videos/Claude recordings")
    os.makedirs(outdir, exist_ok=True)
    name = a.get("name") or time.strftime("Recording %Y-%m-%d %H.%M.%S")
    out = os.path.join(outdir, name + ".mp4")
    d = tempfile.mkdtemp(prefix="hands-rec-")
    try:
        frames, t0 = [], time.time()
        while time.time() - t0 < secs:
            f = os.path.join(d, "f%05d.png" % len(frames))
            _run(["spectacle", "-b", "-n", "-f", "-o", f], timeout=20)
            if os.path.exists(f) and os.path.getsize(f) > 0:
                frames.append((f, time.time()))
        if len(frames) < 2:
            raise RuntimeError("Couldn't capture the screen")
        lst = os.path.join(d, "list.txt")
        with open(lst, "w") as fh:
            for i, (f, t) in enumerate(frames):
                nxt = frames[i + 1][1] if i + 1 < len(frames) else t + 0.5
                fh.write("file '%s'\nduration %.3f\n" % (f, max(0.05, nxt - t)))
            fh.write("file '%s'\n" % frames[-1][0])
        r = _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                  "-vf", "scale=1920:-2,fps=10", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                  "-pix_fmt", "yuv420p", out], timeout=300)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg: " + (r.stderr or "").strip()[-300:])
    finally:
        shutil.rmtree(d, ignore_errors=True)
    msg = "Recorded %ds (%d frames) to %s" % (secs, len(frames), out)
    if a.get("send_to_phone"):
        try:
            phone_send_file({"path": out}); msg += " and sent it to the phone"
        except Exception as e:
            msg += " (couldn't send to phone: %s)" % e
    return _txt(msg)


TOOLS = [
    {"name": "phone_status", "description": "Glen's phone over KDE Connect: battery, charging, signal.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "phone_notifications", "description": "List the notifications currently showing on Glen's phone.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "phone_texts",
     "description": "Glen's text messages: the latest message in each conversation, newest first. contact = part of a number to filter; count (default 10). Private - only when Glen asks.",
     "inputSchema": {"type": "object", "properties": {"contact": {"type": "string"}, "count": {"type": "integer"}}}},
    {"name": "phone_send_text",
     "description": "Send a text message from Glen's phone. ONLY when Glen has asked for this exact message to this exact number.",
     "inputSchema": {"type": "object", "properties": {"number": {"type": "string"}, "message": {"type": "string"}},
                     "required": ["number", "message"]}},
    {"name": "phone_send_file", "description": "Send a file from the laptop to Glen's phone (lands in its Downloads).",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "phone_ring", "description": "Make Glen's phone ring loudly so he can find it.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "media",
     "description": "Control music/video players and sound. action: status (default), play, pause, play_pause, next, previous, stop, volume (level 0-100; system volume unless player given), mute, unmute. player = part of a player's name, e.g. 'ytmdesktop', 'chromium'.",
     "inputSchema": {"type": "object", "properties": {"action": {"type": "string"}, "player": {"type": "string"},
                                                     "level": {"type": "integer"}}}},
    {"name": "wait_for_text",
     "description": "Wait until some words appear on screen (OCR) - or disappear, with gone=true - before carrying on. timeout seconds (default 60), every = seconds between looks (default 2), region=[x,y,w,h].",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "timeout": {"type": "integer"},
                                                     "gone": {"type": "boolean"}, "every": {"type": "number"},
                                                     "region": {"type": "array", "items": {"type": "integer"}}},
                     "required": ["text"]}},
    {"name": "speak",
     "description": "Say something out loud through Glen's speakers, in Tiffany's voice (Gemma's Chatterbox service); falls back to a plain voice if that isn't running. Sound tags like [chuckle] work.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "record_screen",
     "description": "Record a short clip of Glen's screen (about 2 frames a second, up to 60 s) to ~/Videos/Claude recordings as .mp4. send_to_phone=true sends it to his phone too.",
     "inputSchema": {"type": "object", "properties": {"seconds": {"type": "integer"}, "name": {"type": "string"},
                                                     "send_to_phone": {"type": "boolean"}}}},
]

HANDLERS = {"phone_status": phone_status, "phone_notifications": phone_notifications, "phone_texts": phone_texts,
            "phone_send_text": phone_send_text, "phone_send_file": phone_send_file, "phone_ring": phone_ring,
            "media": media, "wait_for_text": wait_for_text, "speak": speak, "record_screen": record_screen}


def install(tools, handlers, env, read_screen):
    _H.update(env=env, read_screen=read_screen)
    have = {t["name"] for t in tools}
    tools.extend(t for t in TOOLS if t["name"] not in have)
    handlers.update(HANDLERS)
