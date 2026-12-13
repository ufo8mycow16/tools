# Warcraft Adventures: Lord of the Clans - original picture decoder
`lotc_bmap.py` - Python port of Silureth's wa-orcbook (MIT/Apache) BMAP/LZSS/CTBL decoder: reads the original game's room
backgrounds and sprites into PNGs (rows stored bottom-up; LZSS with 16-bit LE flag words; CTBL palette). Used Dec 2026
to decode the original prison room (room001, 1280x480) and the rat-hole close-up for Glen's 3D remake.
