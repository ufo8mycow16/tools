"""Surface heights at set-local points: python3 probe.py set.glb x z [x z ...]"""
import sys
from ground import load, heights
T, org = load(sys.argv[1]); a = sys.argv[2:]
for i in range(0, len(a), 2):
    x, z = float(a[i]), float(a[i+1]); print(x, z, [round(h, 2) for h in heights(T, x, z)[-5:]])
