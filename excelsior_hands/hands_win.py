#!/usr/bin/env python3
"""Excelsior Hands for Windows - lets Claude work on Glen's laptop when it's booted into Windows.
A tiny MCP server: Python standard library (ctypes) + Windows' own PowerShell and WinRT bits
(screenshots, OCR, toasts, speech, media session). Nothing downloaded. Third Moon Interactive, Dec 2026.
Same tool names as the Linux hands, so Claude works the same way on both sides."""
import base64, ctypes, ctypes.wintypes as wt, json, os, shutil, subprocess, sys, tempfile, time

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
LOGDIR = os.path.join(HOME, "AppData", "Local", "excelsior-hands")
os.makedirs(LOGDIR, exist_ok=True)
MAX_OUT = 60000
NOWIN = 0x08000000  # CREATE_NO_WINDOW

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # real pixels everywhere
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi
for _t in (sys.stdin, sys.stdout):
    try:
        _t.reconfigure(encoding="utf-8", newline="\n")
    except Exception:
        pass


def _txt(s):
    return [{"type": "text", "text": s}]


def clip(s):
    return s if len(s) <= MAX_OUT else s[:MAX_OUT // 2] + "\n...[cut]...\n" + s[-MAX_OUT // 2:]


def ps(script, timeout=120, inp=None):
    """Run a Windows PowerShell 5.1 script (has WinRT), return stdout; raise on failure."""
    fd, path = tempfile.mkstemp(suffix=".ps1", prefix="hands-")
    with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
        f.write("$ErrorActionPreference='Stop'\n[Console]::OutputEncoding=[Text.Encoding]::UTF8\n" + script)
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", path],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           input=inp, creationflags=NOWIN)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "PowerShell failed").strip()[-800:])
    return r.stdout


def psq(s):
    return "'" + str(s).replace("'", "''") + "'"


# ---------------- commands ----------------
def run_command(a):
    cmd = a["command"]
    cwd = os.path.expanduser(a.get("cwd") or HOME)
    shell = (a.get("shell") or "powershell").lower()
    argv = ["cmd.exe", "/c", cmd] if shell == "cmd" else ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                                           "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd]
    if a.get("background"):
        log = os.path.join(LOGDIR, "job-%d.log" % int(time.time() * 1000))
        with open(log, "w") as f:
            p = subprocess.Popen(argv, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 creationflags=NOWIN | 0x00000200)  # new process group
        return _txt("Started in background, pid %d. Log: %s" % (p.pid, log))
    t = max(1, min(int(a.get("timeout") or 120), 3600))
    try:
        r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=t, stdin=subprocess.DEVNULL, creationflags=NOWIN)
        out = "exit code: %d\n--- stdout ---\n%s\n--- stderr ---\n%s" % (r.returncode, clip(r.stdout or ""), clip(r.stderr or ""))
    except subprocess.TimeoutExpired as e:
        out = "Timed out after %ds.\n%s" % (t, clip(e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")))
    return _txt(out)


# ---------------- screenshots ----------------
_SHOT_PS = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public class HDpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }'
[HDpi]::SetProcessDPIAware() | Out-Null
$b = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
$out = %OUT%
if ($out.EndsWith('.png')) { $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png) }
else {
  $enc = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }
  $p = New-Object System.Drawing.Imaging.EncoderParameters 1
  $p.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter ([System.Drawing.Imaging.Encoder]::Quality), 80L
  $bmp.Save($out, $enc, $p)
}
$g.Dispose(); $bmp.Dispose()
"""


def _grab(path):
    ps(_SHOT_PS.replace("%OUT%", psq(path)), timeout=30)


def screenshot(a):
    d = tempfile.mkdtemp(prefix="hands-")
    try:
        f = os.path.join(d, "shot.jpg")
        _grab(f)
        with open(f, "rb") as fh:
            data = base64.b64encode(fh.read()).decode()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return [{"type": "image", "data": data, "mimeType": "image/jpeg"}]


# ---------------- mouse and keyboard (SendInput) ----------------
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _mouse(flags, data=0):
    i = INPUT(type=0); i.u.mi = MOUSEINPUT(0, 0, data, flags, 0, 0); return i


def _key(vk=0, scan=0, flags=0):
    i = INPUT(type=1); i.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0); return i


BTN = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}


def _move(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.03)


def click(a):
    _move(a["x"], a["y"])
    down, up = BTN.get((a.get("button") or "left").lower(), BTN["left"])
    for _ in range(2 if a.get("double") else 1):
        _send(_mouse(down), _mouse(up))
        time.sleep(0.06)
    return _txt("Clicked at %d,%d" % (a["x"], a["y"]))


def move_mouse(a):
    _move(a["x"], a["y"])
    return _txt("Mouse at %d,%d" % (a["x"], a["y"]))


def type_text(a):
    for ch in a["text"]:
        if ch == "\n":
            _send(_key(0x0D), _key(0x0D, flags=2))
        else:
            b = ch.encode("utf-16-le")  # one or two UTF-16 units (emoji are two)
            for k in range(0, len(b), 2):
                code = b[k] | (b[k + 1] << 8)
                _send(_key(0, code, 0x0004), _key(0, code, 0x0004 | 0x0002))
        time.sleep(0.006)
    return _txt("Typed %d characters" % len(a["text"]))


VK = {"enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "backspace": 0x08, "space": 0x20,
      "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "super": 0x5B, "meta": 0x5B,
      "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
      "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "capslock": 0x14, "print": 0x2C, "menu": 0x5D,
      "minus": 0xBD, "equal": 0xBB, "comma": 0xBC, "dot": 0xBE, "slash": 0xBF, "semicolon": 0xBA,
      "apostrophe": 0xDE, "grave": 0xC0, "backslash": 0xDC, "leftbrace": 0xDB, "rightbrace": 0xDD,
      "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD, "playpause": 0xB3, "next": 0xB0, "previous": 0xB1}
for _i in range(1, 25):
    VK["f%d" % _i] = 0x6F + _i
EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x26, 0x28, 0x25, 0x27, 0x5B, 0x5D}


def _vk(k):
    if k in VK:
        return VK[k]
    if len(k) == 1 and (k.isalnum()):
        return ord(k.upper())
    raise RuntimeError("Unknown key: %s" % k)


def press_keys(a):
    for combo in a["keys"].split():
        codes = [_vk(k) for k in combo.lower().split("+")]
        ins = [_key(c, flags=1 if c in EXTENDED else 0) for c in codes]
        ins += [_key(c, flags=(1 if c in EXTENDED else 0) | 2) for c in reversed(codes)]
        _send(*ins)
        time.sleep(0.05)
    return _txt("Pressed %s" % a["keys"])


def scroll(a):
    n = int(a["amount"])
    _send(_mouse(0x0800, ctypes.c_uint32(-120 * n).value))
    return _txt("Scrolled %d" % n)


def drag(a):
    _move(a["from_x"], a["from_y"])
    _send(_mouse(0x0002)); time.sleep(0.15)
    for k in range(1, 13):
        _move(a["from_x"] + (a["to_x"] - a["from_x"]) * k / 12, a["from_y"] + (a["to_y"] - a["from_y"]) * k / 12)
    time.sleep(0.2); _send(_mouse(0x0004))
    return _txt("Dragged from %d,%d to %d,%d" % (a["from_x"], a["from_y"], a["to_x"], a["to_y"]))


# ---------------- windows ----------------
EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def _title(h):
    n = user32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(h, b, n + 1)
    return b.value


def _proc(h):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    hp = kernel32.OpenProcess(0x1000, False, pid.value)
    name = "?"
    if hp:
        b = ctypes.create_unicode_buffer(520); sz = wt.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(hp, 0, b, ctypes.byref(sz)):
            name = os.path.basename(b.value)
        kernel32.CloseHandle(hp)
    return name


def _rect(h):
    r = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _windows():
    out = []
    fg = user32.GetForegroundWindow()

    def cb(h, _):
        if not user32.IsWindowVisible(h):
            return True
        if user32.GetWindowLongW(h, -20) & 0x80:  # WS_EX_TOOLWINDOW
            return True
        cloaked = ctypes.c_int(0)
        dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
        t = _title(h)
        if cloaked.value or not t or user32.GetWindow(h, 4):  # owned popups skipped
            return True
        x, y, w, hh = _rect(h)
        out.append({"id": str(int(h)), "app": _proc(h), "title": t, "active": h == fg,
                    "minimized": bool(user32.IsIconic(h)), "x": x, "y": y, "width": w, "height": hh, "h": h})
        return True
    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return out


def _find(q):
    q = str(q).lower()
    ws = _windows()
    for w in ws:
        if w["id"] == q:
            return w
    for key in ("title", "app"):
        for w in ws:
            if q in w[key].lower():
                return w
    return None


def list_windows(a):
    ws = _windows()
    rows = ["%s%s - %s  [%s]  at %d,%d size %dx%d%s" % ("* " if w["active"] else "  ", w["app"], w["title"], w["id"],
                                                       w["x"], w["y"], w["width"], w["height"],
                                                       "  (minimised)" if w["minimized"] else "") for w in ws]
    return _txt("Windows (* = active, positions in screenshot pixels):\n" + "\n".join(rows) if rows else "No windows found.")


def _focus(h):
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)
    user32.keybd_event(0x12, 0, 0, 0); user32.keybd_event(0x12, 0, 2, 0)  # lets us take the foreground
    user32.SetForegroundWindow(h)
    user32.BringWindowToTop(h)


def window(a):
    w = _find(a["window"])
    if not w:
        return _txt("No window matching '%s'. Use list_windows to see what's open." % a["window"])
    h, act = w["h"], (a.get("action") or "focus").lower()
    if act == "focus":
        _focus(h)
    elif act == "close":
        user32.PostMessageW(h, 0x0010, 0, 0)
    elif act in ("minimize", "minimise"):
        user32.ShowWindow(h, 6)
    elif act in ("maximize", "maximise"):
        user32.ShowWindow(h, 3); _focus(h)
    elif act == "restore":
        user32.ShowWindow(h, 9); _focus(h)
    elif act == "fullscreen":
        _focus(h); press_keys({"keys": "f11"})
    elif act in ("move", "resize", "place"):
        user32.ShowWindow(h, 9)
        x = a["x"] if a.get("x") is not None else w["x"]; y = a["y"] if a.get("y") is not None else w["y"]
        ww = a["width"] if a.get("width") is not None else w["width"]; hh = a["height"] if a.get("height") is not None else w["height"]
        user32.SetWindowPos(h, 0, int(x), int(y), int(ww), int(hh), 0x0004 | 0x0010)
    else:
        raise RuntimeError("Unknown action %s (focus, close, minimize, maximize, restore, fullscreen, move, resize)" % act)
    time.sleep(0.2)
    n = _find(w["id"]) or w
    return _txt("%s: %s - %s (now at %d,%d size %dx%d)" % (act, n["app"], n["title"], n["x"], n["y"], n["width"], n["height"]))


def wait_for_window(a):
    limit = max(1, min(int(a.get("timeout") or 30), 600)); gone = bool(a.get("gone")); end = time.time() + limit
    while True:
        w = _find(a["window"])
        if bool(w) != gone:
            if gone:
                return _txt("'%s' has closed." % a["window"])
            if a.get("focus"):
                _focus(w["h"])
            return _txt("Found: %s - %s at %d,%d size %dx%d" % (w["app"], w["title"], w["x"], w["y"], w["width"], w["height"]))
        if time.time() > end:
            return _txt("Gave up after %ds: '%s' %s." % (limit, a["window"], "is still open" if gone else "never appeared"))
        time.sleep(0.5)


# ---------------- clipboard and files ----------------
def clipboard_get(a):
    out = ps("$t = Get-Clipboard -Raw; if ($t) { [Console]::Out.Write($t) }")
    return _txt(out if out else "Clipboard is empty (or holds something that isn't text).")


def clipboard_set(a):
    ps("[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())", inp=a["text"])
    return _txt("Copied %d characters to the clipboard" % len(a["text"]))


def _path(p):
    return os.path.abspath(os.path.expanduser(p))


def read_file(a):
    p = _path(a["path"])
    if a.get("binary"):
        with open(p, "rb") as f:
            f.seek(int(a.get("offset") or 0)); data = f.read(int(a.get("limit") or 4_000_000))
        return _txt("base64 %d bytes:\n%s" % (len(data), base64.b64encode(data).decode()))
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    start = max(0, int(a.get("offset") or 1) - 1); limit = int(a.get("limit") or 2000)
    body = "".join("%6d\t%s" % (start + i + 1, l) for i, l in enumerate(lines[start:start + limit]))
    more = "" if start + limit >= len(lines) else "\n[%d more lines - use offset]" % (len(lines) - start - limit)
    return _txt("%s (%d lines)\n%s%s" % (p, len(lines), body, more))


def write_file(a):
    p = _path(a["path"])
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    data = base64.b64decode(a["content"]) if a.get("binary") else a["content"]
    if a.get("append"):
        with open(p, "ab" if a.get("binary") else "a", **({} if a.get("binary") else {"encoding": "utf-8", "newline": ""})) as f:
            f.write(data)
    else:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".hands-")
        with os.fdopen(fd, "wb" if a.get("binary") else "w", **({} if a.get("binary") else {"encoding": "utf-8", "newline": ""})) as f:
            f.write(data)
        os.replace(tmp, p)
    return _txt("%s %s (%d %s)" % ("Appended to" if a.get("append") else "Wrote", p, len(data), "bytes" if a.get("binary") else "characters"))


# ---------------- pop-ups and phone ----------------
_TOAST_PS = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$x = $t.GetElementsByTagName('text')
$x.Item(0).AppendChild($t.CreateTextNode(%TITLE%)) | Out-Null
$x.Item(1).AppendChild($t.CreateTextNode(%MSG%)) | Out-Null
$n = [Windows.UI.Notifications.ToastNotification]::new($t)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe').Show($n)
"""


def _kdc():
    for p in (r"C:\Program Files\KDE Connect\bin\kdeconnect-cli.exe", r"C:\Program Files\KDE Connect\kdeconnect-cli.exe",
              os.path.join(HOME, r"AppData\Local\Programs\KDE Connect\bin\kdeconnect-cli.exe")):
        if os.path.exists(p):
            return p
    w = shutil.which("kdeconnect-cli")
    if w:
        return w
    raise RuntimeError("KDE Connect isn't installed on the Windows side yet (it's free in the Microsoft Store), so the phone can't be reached from Windows")


def _phone_cli(*args):
    cli = _kdc()
    ids = subprocess.run([cli, "-a", "--id-only"], capture_output=True, text=True, timeout=30, creationflags=NOWIN).stdout.split()
    if not ids:
        raise RuntimeError("No paired phone is reachable through KDE Connect on Windows")
    r = subprocess.run([cli, "-d", ids[0]] + list(args), capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip())
    return r.stdout


def notify(a):
    title, msg, done = a.get("title") or "Claude", a["message"], []
    if a.get("screen", True):
        try:
            ps(_TOAST_PS.replace("%TITLE%", psq(title)).replace("%MSG%", psq(msg))); done.append("screen")
        except Exception as e:
            done.append("screen FAILED: %s" % e)
    if a.get("phone"):
        try:
            _phone_cli("--ping-msg", "%s: %s" % (title, msg)); done.append("phone")
        except Exception as e:
            done.append("phone FAILED: %s" % e)
    return _txt("Sent to " + ", ".join(done))


def phone_send_file(a):
    _phone_cli("--share", _path(a["path"]))
    return _txt("Sent %s to the phone" % os.path.basename(a["path"]))


def phone_ring(a):
    _phone_cli("--ring"); return _txt("Ringing the phone")


def phone_send_text(a):
    _phone_cli("--send-sms", a["message"], "--destination", a["number"])
    return _txt("Text sent to %s" % a["number"])


# ---------------- reading the screen (Windows' own OCR) ----------------
_OCR_PS = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync(%PATH%)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$lines = @()
foreach ($l in $res.Lines) {
  $ws = @(); foreach ($w in $l.Words) { $r = $w.BoundingRect; $ws += @{ t = $w.Text; x = [int]$r.X; y = [int]$r.Y; w = [int]$r.Width; h = [int]$r.Height } }
  $lines += @{ text = $l.Text; words = $ws }
}
$stream.Dispose()
ConvertTo-Json -InputObject @($lines) -Depth 5 -Compress
"""


def _ocr(a):
    d = tempfile.mkdtemp(prefix="hands-ocr-")
    try:
        f = os.path.join(d, "shot.png")
        _grab(f)
        lines = json.loads(ps(_OCR_PS.replace("%PATH%", psq(f)), timeout=120).strip() or "[]")
    finally:
        shutil.rmtree(d, ignore_errors=True)
    reg = a.get("region")
    out = []
    for l in lines or []:
        ws = [w for w in (l.get("words") or []) if not reg or (reg[0] <= w["x"] <= reg[0] + reg[2] and reg[1] <= w["y"] <= reg[1] + reg[3])]
        if not ws:
            continue
        x1 = min(w["x"] for w in ws); y1 = min(w["y"] for w in ws)
        x2 = max(w["x"] + w["w"] for w in ws); y2 = max(w["y"] + w["h"] for w in ws)
        out.append({"text": " ".join(w["t"] for w in ws), "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2, "words": ws})
    out.sort(key=lambda l: (l["cy"] // 12, l["cx"]))
    return out


def _hits(lines, want):
    hits = []
    for l in lines:
        if want in l["text"].lower():
            ws = l["words"]; tw = [w["t"].lower() for w in ws]; first = want.split()[0]
            i = next((k for k, t in enumerate(tw) if first in t), 0); j = min(len(ws), i + len(want.split()))
            x1 = ws[i]["x"]; x2 = ws[j - 1]["x"] + ws[j - 1]["w"]
            y1 = min(w["y"] for w in ws[i:j]); y2 = max(w["y"] + w["h"] for w in ws[i:j])
            hits.append(((x1 + x2) // 2, (y1 + y2) // 2, l["text"]))
    return hits


def read_screen(a):
    lines = _ocr(a)
    want = (a.get("find") or "").strip().lower()
    if want:
        hits = _hits(lines, want)
        if not hits:
            return _txt("Couldn't see '%s' on screen." % want)
        return _txt("Found (click points in screenshot pixels):\n" + "\n".join("'%s' at %d,%d   (line: %s)" % (want, x, y, t) for x, y, t in hits))
    return _txt("Text on screen (centre x,y in screenshot pixels):\n" + "\n".join("%5d,%-5d %s" % (l["cx"], l["cy"], l["text"]) for l in lines)
                if lines else "No readable text on screen.")


def click_text(a):
    hits = _hits(_ocr(a), a["text"].strip().lower()); n = max(1, int(a.get("occurrence") or 1))
    if len(hits) < n:
        return _txt("Couldn't see '%s' on screen." % a["text"])
    x, y, line = hits[n - 1]
    click({"x": x, "y": y, "button": a.get("button"), "double": a.get("double")})
    return _txt("Clicked '%s' at %d,%d (line: %s)" % (a["text"], x, y, line))


def wait_for_text(a):
    want = a["text"].strip().lower(); gone = bool(a.get("gone"))
    limit = max(1, min(int(a.get("timeout") or 60), 1800)); every = max(1.0, float(a.get("every") or 2)); end = time.time() + limit
    while True:
        hits = _hits(_ocr(a), want)
        if bool(hits) != gone:
            return _txt(("'%s' has gone from the screen." % a["text"]) if gone else "Found '%s' at %d,%d" % (a["text"], hits[0][0], hits[0][1]))
        if time.time() > end:
            return _txt("Gave up after %ds: '%s' %s." % (limit, a["text"], "is still on screen" if gone else "never appeared"))
        time.sleep(every)


# ---------------- media ----------------
_MEDIA_PS = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime] | Out-Null
$m = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
foreach ($s in $m.GetSessions()) {
  $p = Await ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
  "{0}: {1} - {2} - {3}" -f $s.SourceAppUserModelId, $s.GetPlaybackInfo().PlaybackStatus, $p.Artist, $p.Title
}
"""


def media(a):
    act = (a.get("action") or "status").lower().replace("-", "_").replace(" ", "_")
    keys = {"play": 0xB3, "pause": 0xB3, "play_pause": 0xB3, "toggle": 0xB3, "next": 0xB0, "skip": 0xB0,
            "previous": 0xB1, "back": 0xB1, "stop": 0xB2, "mute": 0xAD, "unmute": 0xAD, "toggle_mute": 0xAD}
    if act == "status":
        try:
            out = ps(_MEDIA_PS).strip()
        except Exception as e:
            out = "Couldn't read what's playing (%s)" % e
        return _txt(out or "Nothing is playing.")
    if act == "volume":
        lvl = max(0, min(int(a.get("level") if a.get("level") is not None else 50), 100))
        for _ in range(50):
            _send(_key(0xAE), _key(0xAE, flags=2))
        for _ in range(lvl // 2):
            _send(_key(0xAF), _key(0xAF, flags=2))
        return _txt("System volume set to about %d%%" % (lvl // 2 * 2))
    if act not in keys:
        raise RuntimeError("Unknown action %s (status, play, pause, play_pause, next, previous, stop, volume, mute, unmute)" % act)
    _send(_key(keys[act], flags=1), _key(keys[act], flags=3))
    time.sleep(0.6)
    return _txt("%s sent. %s" % (act.replace("_", "/"), media({"action": "status"})[0]["text"]))


# ---------------- talking and recordings ----------------
def speak(a):
    ps("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
       "[Console]::InputEncoding=[Text.Encoding]::UTF8; $s.Speak([Console]::In.ReadToEnd())",
       timeout=600, inp=__import__("re").sub(r"\[[^\]]{1,24}\]", " ", a["text"]))
    return _txt("Said it out loud (Windows voice - Tiffany's voice lives on the Linux side).")


_RECORD_PS = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public class HDpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }'
[HDpi]::SetProcessDPIAware() | Out-Null
$b = [System.Windows.Forms.SystemInformation]::VirtualScreen
$enc = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }
$p = New-Object System.Drawing.Imaging.EncoderParameters 1
$p.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter ([System.Drawing.Imaging.Encoder]::Quality), 85L
$sw = [Diagnostics.Stopwatch]::StartNew(); $i = 0
while ($sw.Elapsed.TotalSeconds -lt %SECS%) {
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  $g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
  $bmp.Save((Join-Path %DIR% ('f{0:D5}.jpg' -f $i)), $enc, $p); $g.Dispose(); $bmp.Dispose()
  "{0} {1}" -f $i, $sw.Elapsed.TotalSeconds; $i++
  Start-Sleep -Milliseconds 80
}
"""

FFMPEG = [r"C:\Program Files\Topaz Labs LLC\Topaz Video AI\ffmpeg.exe"]


def record_screen(a):
    secs = max(1, min(int(a.get("seconds") or 10), 60))
    outdir = os.path.join(HOME, "Videos", "Claude recordings"); os.makedirs(outdir, exist_ok=True)
    name = a.get("name") or time.strftime("Recording %Y-%m-%d %H.%M.%S")
    d = tempfile.mkdtemp(prefix="hands-rec-")
    try:
        times = [tuple(map(float, l.split())) for l in ps(_RECORD_PS.replace("%SECS%", str(secs)).replace("%DIR%", psq(d)),
                                                         timeout=secs + 60).split("\n") if l.strip()]
        ff = shutil.which("ffmpeg") or next((f for f in FFMPEG if os.path.exists(f)), None)
        if not ff:
            keep = os.path.join(outdir, name); shutil.copytree(d, keep)
            return _txt("Captured %d frames to %s (no ffmpeg on Windows to make a video)" % (len(times), keep))
        lst = os.path.join(d, "list.txt")
        with open(lst, "w") as fh:
            for k, (i, t) in enumerate(times):
                nxt = times[k + 1][1] if k + 1 < len(times) else t + 0.3
                fh.write("file '%s'\nduration %.3f\n" % (os.path.join(d, "f%05d.jpg" % int(i)).replace("\\", "/"), max(0.03, nxt - t)))
            fh.write("file '%s'\n" % os.path.join(d, "f%05d.jpg" % int(times[-1][0])).replace("\\", "/"))
        out = os.path.join(outdir, name + ".mp4")
        r = subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-vf", "scale=1920:-2,fps=10",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p", out],
                           capture_output=True, text=True, timeout=300, creationflags=NOWIN)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg: " + (r.stderr or "")[-300:])
    finally:
        shutil.rmtree(d, ignore_errors=True)
    msg = "Recorded %ds (%d frames) to %s" % (secs, len(times), out)
    if a.get("send_to_phone"):
        try:
            phone_send_file({"path": out}); msg += " and sent it to the phone"
        except Exception as e:
            msg += " (couldn't send to phone: %s)" % e
    return _txt(msg)


# ---------------- tool list ----------------
def T(name, desc, props=None, req=None):
    return {"name": name, "description": desc,
            "inputSchema": {"type": "object", "properties": props or {}, **({"required": req} if req else {})}}


S, I, B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
REG = {"type": "array", "items": {"type": "integer"}}
TOOLS = [
    T("run_command", "WINDOWS side. Run a PowerShell command (shell='cmd' for cmd.exe) on Glen's laptop as Glen. Returns exit code, stdout, stderr. background=true for long jobs (returns a log file).",
      {"command": S, "cwd": S, "timeout": I, "background": B, "shell": S}, ["command"]),
    T("screenshot", "Take a screenshot of Glen's whole screen (Windows)."),
    T("click", "Move the mouse to x,y (screenshot pixels) and click. button left/right/middle; double=true.", {"x": I, "y": I, "button": S, "double": B}, ["x", "y"]),
    T("move_mouse", "Move the mouse to x,y (screenshot pixels).", {"x": I, "y": I}, ["x", "y"]),
    T("type_text", "Type text into whatever has focus.", {"text": S}, ["text"]),
    T("press_keys", "Press a key or combo, e.g. 'enter', 'ctrl+c', 'alt+f4', 'win', 'ctrl+shift+esc'. Several separated by spaces are pressed in turn.", {"keys": S}, ["keys"]),
    T("scroll", "Scroll the mouse wheel at the current spot. positive = down, negative = up (notches).", {"amount": I}, ["amount"]),
    T("drag", "Drag and drop with the left button from from_x,from_y to to_x,to_y.", {"from_x": I, "from_y": I, "to_x": I, "to_y": I}, ["from_x", "from_y", "to_x", "to_y"]),
    T("list_windows", "List open windows: app, title, id, active, position and size."),
    T("window", "Do something to a window (part of title, app name, or id): action focus (default), close, minimize, maximize, restore, fullscreen, move (x,y), resize (width,height).",
      {"window": S, "action": S, "x": I, "y": I, "width": I, "height": I}, ["window"]),
    T("wait_for_window", "Wait until a window opens (or closes with gone=true). timeout seconds (default 30); focus=true brings it to the front.",
      {"window": S, "timeout": I, "gone": B, "focus": B}, ["window"]),
    T("clipboard_get", "Read the text on the clipboard."),
    T("clipboard_set", "Put text on the clipboard.", {"text": S}, ["text"]),
    T("read_file", "Read a file directly. Numbered lines, offset (1-based) and limit (default 2000). binary=true returns base64.",
      {"path": S, "offset": I, "limit": I, "binary": B}, ["path"]),
    T("write_file", "Write a file directly (creates folders, safe swap-in). append=true adds to the end; binary=true means content is base64.",
      {"path": S, "content": S, "append": B, "binary": B}, ["path", "content"]),
    T("notify", "Windows pop-up notification, and/or phone ping (needs KDE Connect on Windows). phone=true, screen=false to skip the pop-up.",
      {"message": S, "title": S, "phone": B, "screen": B}, ["message"]),
    T("read_screen", "Read the text on screen with Windows' own OCR, with centre x,y of each line. find='words' returns where they are; region=[x,y,w,h].",
      {"find": S, "region": REG}),
    T("click_text", "Find words on screen (OCR) and click them. occurrence=2 for the second match; button/double as for click.",
      {"text": S, "occurrence": I, "button": S, "double": B, "region": REG}, ["text"]),
    T("wait_for_text", "Wait until words appear on screen (or disappear with gone=true). timeout seconds (default 60), every seconds between looks.",
      {"text": S, "timeout": I, "gone": B, "every": {"type": "number"}, "region": REG}, ["text"]),
    T("media", "Music/video and sound: action status (default - what's playing), play, pause, play_pause, next, previous, stop, volume (level 0-100), mute, unmute.",
      {"action": S, "level": I}),
    T("speak", "Say something out loud with the Windows voice.", {"text": S}, ["text"]),
    T("record_screen", "Record a short clip of the screen (up to 60 s) to Videos\\Claude recordings as .mp4. send_to_phone=true sends it to the phone (needs KDE Connect on Windows).",
      {"seconds": I, "name": S, "send_to_phone": B}),
    T("phone_send_file", "Send a file to Glen's phone (needs KDE Connect on Windows).", {"path": S}, ["path"]),
    T("phone_ring", "Make Glen's phone ring (needs KDE Connect on Windows)."),
    T("phone_send_text", "Send a text from Glen's phone. ONLY when Glen asked for this exact message to this exact number (needs KDE Connect on Windows).",
      {"number": S, "message": S}, ["number", "message"]),
]

HANDLERS = {"run_command": run_command, "screenshot": screenshot, "click": click, "move_mouse": move_mouse,
            "type_text": type_text, "press_keys": press_keys, "scroll": scroll, "drag": drag,
            "list_windows": list_windows, "window": window, "wait_for_window": wait_for_window,
            "clipboard_get": clipboard_get, "clipboard_set": clipboard_set, "read_file": read_file, "write_file": write_file,
            "notify": notify, "read_screen": read_screen, "click_text": click_text, "wait_for_text": wait_for_text,
            "media": media, "speak": speak, "record_screen": record_screen,
            "phone_send_file": phone_send_file, "phone_ring": phone_ring, "phone_send_text": phone_send_text}


def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n"); sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        mid, method = req.get("id"), req.get("method")
        if mid is None:
            continue
        p = req.get("params") or {}
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": p.get("protocolVersion", "2025-06-18"),
                                                          "capabilities": {"tools": {}},
                                                          "serverInfo": {"name": "excelsior-hands", "version": "1.2-windows"}}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            try:
                content = HANDLERS[p.get("name")](p.get("arguments") or {})
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": content}})
            except Exception as e:
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "Error: %s" % e}], "isError": True}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Unknown method"}})


if __name__ == "__main__":
    main()
