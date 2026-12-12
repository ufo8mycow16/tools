"""Hook hands_more.py into hands.py (after hands_extra). Safe to run twice."""
import os, shutil
p = os.path.expanduser("~/excelsior-hands/hands.py")
t = open(p).read()
if "hands_more" not in t:
    shutil.copy(p, p + ".before-more")
    anchor = "def send(msg):"
    hook = '''# ---- more hands: phone, media, wait for text, talking, recordings ----
try:
    import hands_more
    hands_more.install(TOOLS, HANDLERS, desktop_env, HANDLERS["read_screen"])
except Exception as _e:
    sys.stderr.write("Excelsior Hands: more hands didn't load: %s\\n" % _e)

'''
    t = t.replace(anchor, hook + anchor, 1)
    t = t.replace('"version": "1.1"', '"version": "1.2"', 1)
    open(p, "w").write(t)
print("hooked more")
