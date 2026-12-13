"""Lord of the Clans - a reference voice for every speaker, cut from WoW's own recordings (Glen's install first, then
Blizzard's CDN). Each reference is up to ~25 s of that character's (or the nearest WoW NPC's) lines, joined with short
gaps, 24 kHz mono - what Chatterbox Turbo conditions on.

    python3 make_voice_refs.py OUT_FOLDER
"""
import os, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wowchar import Files

OUT = sys.argv[1]
# voice folder -> WoW sound folders to take lines from (first that has enough wins; the rest top up)
SOURCES = {
    'gazlowe': ['gazlowe'],
    'drekthar_the_shaman': ['drekthar', 'farseer_drekthar'],
    'grom_hellscream': ['grommash_hellscream', 'grommash'],
    'orgrim_doomhammer': ['ogrim', 'orgrim_doomhammer'],
    'kargath_bladefist': ['kargath', 'warchiefkargath'],
    'kilrogg_deadeye': ['kilrog', 'orcmaleaggressive01'],
    'zuljin': ['zuljin'],
    'alexstrasza': ['alexstrasza_the_life-binder', 'alexstrasza'],
    'deathwing': ['deathwing'],
    'lieutenant_blackmoore': ['humanmaleofficialnpc'],
    'rend': ['blackhand', 'orcmale_chaotic01'],
    'maim': ['orcmaleaggresive02', 'felorcmale'],
    'nazgrel': ['orcmale_warrior01', 'genericorcmaleburly'],
    'warsong_orc': ['orcmale_warrior02'],
    'warsong_messenger': ['genorcmale1', 'siegeorcmale'],
    'frostwolf_scout': ['genorcmale2', 'caporcmale'],
    'zargil_tribal_elder': ['genorcmale3', 'orcmalestandardnpc'],
    'baelgun_tribal_elder': ['genorcmale4', 'executionerorcmale', 'twicultistorcmale'],
    'clawhand': ['orcmaleshadynpc'],
    'shattered_hand_orc': ['smdorcmale1'],
    'intoxicated_orc': ['smdorcmale2'],
    'drunken_orc': ['smdorcmale3'],
    'dragonmaw_grunt': ['orcmaleguardnpc'],
    'uglaz_the_orc_guard': ['genorcmale5'],
    'muggroth': ['ogremage', 'ogreking', 'ogre'],
    'muggroths_other_head': ['ogredumb', 'ogredumb2'],
    'dwarf': ['dwarfmalegrimnpc'],
    'dwarven_captain': ['kurdran_wildhammer', 'dwarfmaleguardnpc'],
    'shield_maiden': ['dwarffemaleyoungnpc'],
    'seamstress': ['dwarffemalematernalnpc'],
    'saddle_stitcher': ['dwarfmalestandardnpc'],
    'gnome_engineer': ['gnomemalestandardnpc'],
    'gnome_inventor': ['gnomemalezanynpc'],
    'gnome_foreman': ['gnomemaleyoungnpc'],
    'quiet_guard': ['humanmalewarriornpc'],
    'crossbow_guard': ['humanmalestandardnpc'],
    'tower_guard': ['gilneanguardm', 'humanmalemelee'],
    'tower_guard_2': ['stormwind_footman'],
    'gate_guard': ['thinhumanmale', 'humanmaleofficialnpc'],
    'durnholde_soldier': ['footman', 'humanmalestandardnpc'],
    'death_knight': ['npcdeathknightmalemed01'],
    'spirit_of_the_damned': ['guldan'],
    'narrator': ['medivh', 'khadgar', 'humanmalewisenpc'],
    'general': ['generalmarcusjonathan', 'general_marcus_jonathan', 'humanmalemilitarynpc', 'humanmaleofficialnpc'],
}
NAMES = {}
for line in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'listfile.csv'), encoding='utf8', errors='replace'):
    i, _, n = line.rstrip('\r\n').partition(';')
    m = re.match(r'^sound/(?:creature|character)/([^/]+)/[^/]+\.ogg$', n)
    if m and i.isdigit():
        NAMES.setdefault(m.group(1), []).append((n, int(i)))


def dur(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def main():
    os.makedirs(OUT, exist_ok=True)
    F = Files(local_first=True)
    tmp = tempfile.mkdtemp()
    for folder, srcs in SOURCES.items():
        if len(sys.argv) > 2 and folder not in sys.argv[2:]:
            continue
        out = os.path.join(OUT, folder + '.wav')
        if os.path.exists(out):
            continue
        clips = []
        for s in srcs:
            for n, i in sorted(NAMES.get(s, [])):
                # skip effort grunts / deaths / footsteps - we want speech
                stem = n.split('/')[-1].replace(s, '')     # 'deathwing' is not a death sound
                if re.search(r'(attack|wound|death|_die|footstep|step|fidget|emote|battle|cast|swing|_hit|grunt)', stem):
                    continue
                d = F.get(i)
                if not d:
                    continue
                p = os.path.join(tmp, f'{folder}_{len(clips)}.ogg')
                open(p, 'wb').write(d)
                t = dur(p)
                if 0.6 < t < 20:
                    clips.append((t, p))
        clips.sort(reverse=True)
        pick, total = [], 0.0
        for t, p in clips:
            if total > 25:
                break
            pick.append(p)
            total += t
        if not pick:
            print('NO SOURCE', folder, srcs)
            continue
        args, flt = [], ''
        for k, p in enumerate(pick):
            args += ['-i', p]
            flt += f'[{k}:a]aresample=24000,aformat=channel_layouts=mono,apad=pad_dur=0.5[a{k}];'
        flt += ''.join(f'[a{k}]' for k in range(len(pick))) + f'concat=n={len(pick)}:v=0:a=1[o]'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', *args, '-filter_complex', flt, '-map', '[o]', out], check=True)
        print(f'{folder:24s} {len(pick):2d} clips {total:5.1f}s  from {srcs}', flush=True)


if __name__ == '__main__':
    main()
