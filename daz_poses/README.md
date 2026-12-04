# Daz pose converter (Dec 2026)

Turns Daz **pose and animation presets (.duf)** from any Genesis generation into another - no Daz Studio.
Main use: Glen's Genesis 1, 2, 3 and **9** pose packs -> **Genesis 8** presets, because the games (Vulcan Fury,
Unreleased) read Genesis 8 bone names (`core/characters/motion/DazPose.gd`, `tools/anim/daz_anim_convert.gd`). Those
clips go onto the Mixamo skeleton, so they play on Genesis 8 AND Genesis 9 people alike.

    python3 daz_pose_convert.py IN [OUT] [--from g1|g2|g3|g8|g9] [--to g8|g9]

- `IN` = one .duf or a whole folder (every .duf under it, folders kept). `OUT` defaults to `IN_g8`.
- `--from` is read from the file (bone names + "Genesis 8" / "G8M" / "G3F" in the file or its name). Genesis 3 and 8
  share bone names, as do 1 and 2 - if a file doesn't say which, it's skipped with a note; give `--from`.
- `--no-hip-move` leaves out the hip's position (keeps its turn) - for riding/sitting poses whose numbers place the
  figure against a prop, when the game seats the figure itself (the Black Knight).
- `--to g9` goes the other way (Genesis 8 poses onto Genesis 9 names).
- **Scene-subset presets** (figure + props in one file, bones written as `lShin:/data/.../Genesis8Male.dsf#lShin?...`)
  come out in the plain form the games' pose reader understands - so `--from g8 --to g8` just cleans one up. Props and
  a second copy of the figure are left out.

## How
The bone tables are **n_alexandru's "G9 Pose Converter"** for Daz Studio (`source/`, BSD-style licence: keep the notice,
free redistribution only - fine for us, we ship converted poses, not the script). `extract_tables.py` reads them into
`g9_tables.json`: each older bone -> its Genesis 9 bone, plus fixed corrections (Genesis 1/2/3 stand in a T-pose: +-45
on the shoulders, wrist/finger fixes for 1/2; Genesis 8's thighs rest 6.57 degrees and its feet 3 degrees differently
from Genesis 9's). To Genesis 8 everything goes source -> Genesis 9 -> Genesis 8 (the Genesis 8 table turned round).
Genesis 8's bend + twist bones (upper arm, forearm, thigh) <-> Genesis 9's single bone: the twist axis (x arms, y thighs)
goes to the Twist bone, the other two to the Bend bone.

Whole-body presets (20+ bones) also get the rest-pose corrections on bones they leave at zero (a Genesis 9 pose that
never keys the feet still lands the Genesis 8 feet where Genesis 9's were). Partial presets only change what they key.

Left out (counted when it runs): scale, the pose-control dials (`pCTRL...` Hand Fist etc. - DazPose.gd ignores them on
Genesis 8 presets too, so a pose that curls fingers only by dial has open hands), bones the other figure doesn't have
(Genesis 8's ears, face-rig bones).

## Checked (4 Dec 2026)
- Round trip G8 -> G9 -> G8 on three of the game's poses (Kneel, Hug, a scene-subset bench pose): every value back to
  within 0.00001 degrees; nothing non-zero lost.
- Rest directions measured from the figure files (G3 from the horse set's Attach Genesis 3 Male.duf, G8 from
  Genesis8Male.dsf, G9 from Genesis9.dsf): G3 and G9 legs rest at the same angle, G8's ~6.5 degrees wider; G3 arms 45
  degrees above G8/G9 - matches the tables. **Vulcan Fury's older `tools/anim/g3_to_g8_pose.py` assumed G3's legs were
  G8's, so its output (the Black Knight's riding poses, REV 1634) spreads the thighs ~6.6 degrees too wide, and it
  guessed the thumb twist - use this tool for Genesis 3 from now on.**
- Not checked: Genesis 1/2 (no packs to hand) - the tables are the community script's.
