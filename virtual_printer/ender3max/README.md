# Ender 3 Max firmware + print-time check (1 Jan 2027)

Built to work out how long Glen's dragon skull would take on his Ender 3 Max against the H2D.

**NOT TESTED ON A PRINTER. Don't flash these as they are.** The board (Creality 4.2.2 type, STM32F103RE, `BOARD_CREALITY_V4`), the
screen and the no-probe setup are guesses. Check what is really in Glen's printer (its board was replaced) and rebuild first.

| folder | what | source |
|---|---|---|
| `jyers/` | Jyers firmware - what Glen uses. His Default-NoProbe template, bed set to 300 x 300 x 340, `FAN_SOFT_PWM` on (the board needs it to build) | github.com/Jyers/Marlin `fe58e94`, whole source kept in `jyers-source-fe58e94.tar.xz` |
| `marlin/` | standard Marlin 2.1.3.1 with its own Ender-3 Max example settings, unchanged | github.com/MarlinFirmware/Marlin tag 2.1.3.1 (`9c9a2bd`) |

## Rebuild
Unpack or clone the source, copy the folder's `.h` files into its `Marlin/` folder, then `pip install platformio` and
`pio run -e STM32F103RE_creality`. About a minute; the .bin lands in `.pio/build/STM32F103RE_creality/`.

## Time a print
`g++ -O2 -o ender_time ender_time.cpp && ./ender_time plate_1.gcode` (Jyers; add `--marlin` for standard Marlin).
It is a re-write of the firmware's movement maths, not the firmware itself running. Leaves out warm-up. Slice with the Ender's limits
set to the firmware's: speeds 500/500/5/25, acceleration 500/500/100/1000, print 500, retract 500, travel 1000, jerk 10/10/0.3/5.
Bambu Studio has no Ender 3 Max: start from its Ender-3 V2 profile and change the bed.

Dragon skull (MakerWorld, 200% of a file already at 120% = 2.4x the raw model, 217 mm tall, 0.2 mm, 2 walls, 15% grid, tree supports):

| printer | time | filament |
|---|---|---|
| H2D, Glen's profile (Bambu Studio 2.8) | 29 h 23 min (Dave's P2S: 29 h) | 1,026 g |
| Ender, Jyers, 50-60 mm/s | 86 h 50 min (Bambu Studio says 87 h 27) | 962 g |
| Ender, Jyers, Bambu's Ender-3 V2 speeds | 96 h 06 min (Bambu Studio says 96 h 26) | 962 g |
| Ender, standard Marlin, same two | 96 h 43 / 104 h 46 | 962 g |
