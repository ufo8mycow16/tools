"""One static WoW doodad (M2) -> .glb, as it stands in the world:  python3 m2static.py FID out.glb"""
import sys, numpy as np
import wowworld as W
F = W.Files(); T = W.Texs(F); T.F = F
ms = W.m2_static(F, int(sys.argv[1]), np.eye(4))
W.write_glb(ms, T, sys.argv[2], np.zeros(3))
