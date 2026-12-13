# prop_fit - a downloaded model as a game prop

    blender -b --python prop_fit.py -- in.glb out.glb SIZE_M

Joins it into one mesh, scales it so its longest side across the floor is SIZE_M metres, centres it and stands it on
the floor (y = 0). First used for Glen's Sketchfab sock and puddle in Thrall's cell (Lord of the Clans, 13 Dec 2026):
Lord of the Clans rooms show assets/models/props/<label>/<label>.glb under a hotspot of that name.
