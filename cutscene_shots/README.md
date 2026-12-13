# cutscene_shots - choose cutscene camera shots without running the game

Renders a Lord of the Clans cutscene scene (episodes/lotc/data/cutscenes.json) in Blender exactly as the game stages
it: the WoW set placed by sets.json (or the scene's own "stage"/"yaw"), the cast at their marks and put down on the
set's ground (like LotcRoom.settle), people moved to where their walks take them before each shot, and every shot in
the scene's "shots" resolved the same way Cutscene.gd does it (fixed pos/look, or built on someone: on/from/dist/h/
look_h/over/side). Letterboxed like the game. Made 13 Dec 2026 for directing the opening to the original movies.

    python3 shotjob.py PAGE SCENE [--plan] [--half 20] [--cut 3] [--only a,b] [--look x,z[,y]]

Writes LotC_WoW/direct/<page>_<scene>/: one PNG per shot, sheet.jpg, plan.png (top-down, ceiling cut away,
cast labelled, a metre grid). --look renders 8 eye-height views from a point (to learn a set).
Needs Blender (`blender` on the PATH); LOTC_GAME = the Godot project if it isn't in the usual place.
SJ_MODEL / SJ_STAGE / SJ_YAW try the scene in another set build.
