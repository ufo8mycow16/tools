# WoW character builder (Dec 2026)

Any World of Warcraft NPC -> one rigged, animated `.glb`, assembled the way the game does it. First built for the
Lord of the Clans remake: Blackmoore, young Thrall, Draka and Durotan from patch 12.1.7's Thrall Lorewalking story.
The recipe follows WoW Model Viewer (develop source, `Source/games/wow`: `CharDetails`, `CharTexture`, `WoWItem`).
No Blizzard files live here - they come from Glen's own install / Blizzard's CDN at run time.

## Set up (on Glen's Kubuntu side; needs python3, numpy, pillow, cmake, ninja)
1. `sh build_casclib.sh <WMV source>/ThirdParty/casclib` -> `build/libcasc.so`
2. Community listfile next to the scripts:
   `curl -sL -o listfile.csv https://github.com/wowdev/wow-listfile/releases/latest/download/community-listfile.csv`
3. Game tables: `python3 pull_db2.py creature creaturedisplayinfo creaturedisplayinfoextra creaturemodeldata creaturedisplayinfooption npcmodelitemslotdisplayinfo chrcustomizationelement chrcustomizationgeoset chrcustomizationmaterial chrcustomizationskinnedmodel chrmodeltexturelayer charcomponenttexturesections chrmodel texturefiledata itemdisplayinfo itemdisplayinfomaterialres modelfiledata componentmodelfiledata componenttexturefiledata helmetgeosetdata`
   (re-pull after a WoW patch; `rm db2/*.db2` first).

## Use
    python3 wowchar.py npc 277121 build/Blackmoore.glb       # NPC (creature) ID
    python3 wowchar.py display 142242 build/Blackmoore.glb   # or a look (CreatureDisplayInfo) ID
    --mixamo    rename bones to Mixamo names (only bodies listed in MIXAMO_MAPS: HD orc male so far)
    --no-anims
`build/<name>/recipe.json` records what was used (choices, geosets, layers, outfit). `look.py model.glb out.png`
gives a quick front/side check render (flat colours, no lighting).

## Files
| file | what |
|---|---|
| `wowchar.py` | the builder: recipe -> textures painted -> meshes picked -> outfit fitted -> .glb |
| `m2glb.py` | one M2 -> rigged glb (Stand/Walk), MD21 + `.skel` skeletons; `ORC_MALE_HD_MIXAMO` bone map |
| `db2.py` | WDC3/4/5 table reader (copy tables, relationship maps, missing encrypted sections skipped) |
| `casc.py` / `casc_online.py` | read files from a local install (`WOW_DIR`, `WOW_PRODUCT`, default Forever `wowf`) / Blizzard's CDN (retail `wow`) via CascLib |
| `pull_db2.py` | fetch tables from the CDN into `db2/` |
| `look.py` | check render |

## What it handles
- Bodies with built-in skeletons (Forever) and with `.skel` files (retail Shadowlands+, incl. parent skeletons).
- Customization choices (CreatureDisplayInfoOption -> ChrCustomizationElement): geosets, skin-sheet layers on the
  layout's sections (blend 4 multiply, 6 overlay, else alpha over), extra skinned models.
- Outfit (NpcModelItemSlotDisplayInfo): NOTE its slot numbers are NOT inventory types (0 head, 1 shoulder, 2 shirt,
  3 chest, 4 belt, 5 legs, 6 boots, 7 wrist, 8 gloves, 9 cape, 10 tabard) - `NPC_SLOT` maps them. Body-texture pieces
  per section, geoset groups per slot (WoWItem rules), race/sex model and texture variants, shoulder L/R by
  PositionIndex, attached models (helm 11, shoulders 6/5, buckle 53) and 'collections' models skinned to the body
  (bones matched by name CRC, then key bone, then nearest pivot).
- Non-character creatures (e.g. Durotan's own model) with their hardcoded textures.
- Palette BLPs decoded in `decode_blp` (Pillow returns them fully transparent - that hid Draka's clothes).
- Face: if no choice sets geoset group 32, the fullest 32xx variant is shown (the *01 one is a tiny placeholder).

## Gotchas / to do
- NPCs not in the client `creature.db2` (most are server-side) need their display ID instead - find it another way.
- Only Stand (0) and Walk (4) are exported, and only when stored in the model/skeleton (flag 0x20); external
  `.anim` files aren't read yet.
- Mixamo maps exist for the HD orc male only; human male/female, orc female etc. still to map.
- Hair choices that are collections models in newer races go through `skinned` - lightly tested.
- The CDN reader downloads whole archive bundles (cache grows to several GB in `cdn_cache/`), but each file is
  then cached in `files/` so rebuilds don't touch the network.
