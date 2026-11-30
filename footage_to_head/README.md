# Footage -> head shape (Dec 2026, first used for T'Pau in Vulcan Fury REV 1626)

Turns TV/film footage of an actor into a better starting face for a Daz Genesis 9 (or 8) character, before Glen's
Face Shaper pass by eye. Shape only - no photo textures (Glen: Daz skins only).

**LICENCE: EMICA / FLAME / MICA are NON-COMMERCIAL ONLY.** Fine for Vulcan Fury (never sold). Never use them for
Glen's future original game. The measuring + shaping half (`find_person`, `pick_frames`, `proportions`, `sculpt_g9`,
`make_g9_dsf`) uses only MediaPipe/FaceNet and doesn't need EMICA at all.

## What actually works (lesson from T'Pau)
EMICA (Max Planck's INFERNO) runs on CPU, but its identity is pulled hard to the average face - on T'Pau it moved the
head only ~2 mm and got the face length backwards. What worked: **measure the actor's proportions straight off the
footage** and shape the Daz head to them.

## Steps
1. Frames: `ffmpeg -ss <start> -to <end> -i episode.mkv -vf fps=4 frames/f_%05d.jpg`
2. `find_person.py frames 4 <start_seconds> faces.json 28:14 30:53` - FaceNet match against 1-3 reference times where
   the actor is clearly on screen; the person = similarity > ~0.8 (check `face_sheet.py` contact sheets).
3. Crop the matches (2.2x the face box), then `pick_frames.py crops best 90` (front-on, mouth shut, sharp, at most 3
   per 3 s). Delete frames with a hand in front of the face.
4. Measure: `proportions.py` (ratios to the outer-eye-corner distance: nose length, eyes-to-chin, jaw/cheek width...),
   median over the picked frames = the target.
5. Daz head: render front (`headrender.py`, pytorch3d), MediaPipe landmarks -> 3D points on the mesh (eye-hole
   landmarks fall through - drop them, see `flame_fit.py`'s robust Umeyama).
6. `sculpt_g9.py` - four smooth named moves (nose length, lower-face length, jaw width, cheek width; ears + back of
   head held by the ear bones' skin weights). Loop: sculpt -> render -> measure -> step toward the target (0.8 gain),
   cap each move ~1.2 cm. Leave the rest to the Face Shaper.
7. `make_g9_dsf.py new_points.npy template.fbx <Id> out.dsf` -> a G9 head-shape .dsf with joint-centre moves (eyes
   included), then Vulcan Fury's `tools/crew/g8_head_swap.py --figure Genesis9 --template X.fbx --base Genesis9.dsf
   --head out.dsf --out New_daz.fbx`.

Optional EMICA route (`emica_cpu.py`, `run_emica.py`, `flame_fit.py`, `transfer.py`, `fit_to_footage.py`): INFERNO
clone, FLAME.zip + FaceReconstruction.zip (download.is.tue.mpg.de/emote) + mica.tar (keeper.mpdl.mpg.de) - needs
"any website" network access; Python 3.10 venv (uv), torch 2.1.2+cpu, numpy 1.26.2, pytorch3d 0.7.5+pt2.1.2cpu from
https://miropsota.github.io/torch_packages_builder, protobuf<5, onnx2torch, insightface antelopev2/buffalo_l. Run from
a folder that isn't the inferno repo root. EMICA processes images in sorted order; its saved names are mangled.

Scripts carry the T'Pau session's absolute paths (/home/claude/work, /home/claude/inferno) - adjust when reusing.
Worked example with results and pictures: vulcan-fury `tools/crew/tpau_build/README.md`.
