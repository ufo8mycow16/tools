"""Face proportions (each divided by the distance between the outer eye corners) from MediaPipe landmark ids."""
import numpy as np
def props(P):          # P (468, 2 or 3) - frontal positions; uses x/y only
    P=np.asarray(P)[:, :2]; d=lambda a,b: np.linalg.norm(P[a]-P[b])
    eo=d(33,263)
    return {"inner eye gap": d(133,362)/eo, "eye width": (d(33,133)+d(263,362))/2/eo,
            "cheek width": d(234,454)/eo, "jaw width": d(172,397)/eo, "mouth width": d(61,291)/eo,
            "nose length": d(168,2)/eo, "nose width": d(129,358)/eo, "nose to mouth": d(2,13)/eo,
            "mouth to chin": d(14,152)/eo, "eyes to chin": d(168,152)/eo, "brow to eye": (d(105,159)+d(334,386))/2/eo,
            "forehead (brow-hairline proxy)": d(9,10)/eo}
