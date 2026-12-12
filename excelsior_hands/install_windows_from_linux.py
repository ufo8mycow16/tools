"""Run on the Linux side with the Windows drive mounted: puts hands_win.py on Windows
(C:\\Users\\Glen\\excelsior-hands) and registers it in the Windows Claude app's settings."""
import glob, json, os, shutil, sys
WIN = sys.argv[1] if len(sys.argv) > 1 else "/run/media/glend/40D01413D0141230"
user = os.path.join(WIN, "Users", "Glen")
dest = os.path.join(user, "excelsior-hands")
os.makedirs(dest, exist_ok=True)
shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "hands_win.py"), os.path.join(dest, "hands_win.py"))
pys = sorted(glob.glob(os.path.join(user, "AppData/Local/Programs/Python/Python3*/python.exe")))
if not pys:
    sys.exit("No Python found on Windows")
py_win = "C:\\" + os.path.relpath(pys[-1], WIN).replace("/", "\\")
cfgs = glob.glob(os.path.join(user, "AppData/Local/Claude-Data/*/claude_desktop_config.json")) + \
       glob.glob(os.path.join(user, "AppData/Local/Packages/Claude_*/LocalCache/Roaming/Claude/claude_desktop_config.json")) + \
       glob.glob(os.path.join(user, "AppData/Roaming/Claude/claude_desktop_config.json"))
if not cfgs:
    sys.exit("Couldn't find the Windows Claude app's settings file")
for cfg in cfgs:
    shutil.copy(cfg, cfg + ".before-hands")
    d = json.load(open(cfg, encoding="utf-8"))
    d.setdefault("mcpServers", {})["excelsior-hands"] = {"command": py_win, "args": ["-u", "C:\\Users\\Glen\\excelsior-hands\\hands_win.py"]}
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
    print("registered in", cfg)
print("python:", py_win)
