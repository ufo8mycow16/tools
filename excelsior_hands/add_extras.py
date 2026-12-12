import os, shutil
p = os.path.expanduser("~/excelsior-hands/hands.py")
t = open(p).read()
if "hands_extra" not in t:
    shutil.copy(p, p + ".before-extras")
    anchor = "def send(msg):"
    hook = '''# ---- extra hands: pop-ups, phone, clipboard, files, windows, reading the screen, drag ----
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import hands_extra
    hands_extra.install(TOOLS, HANDLERS, desktop_env, ydo, _move, screen_scale, click)
except Exception as _e:
    sys.stderr.write("Excelsior Hands: extras didn't load: %s\\n" % _e)

'''
    t = t.replace(anchor, hook + anchor, 1)
    t = t.replace('"version": "1.0"', '"version": "1.1"', 1)
    open(p, "w").write(t)
print("hooked")
