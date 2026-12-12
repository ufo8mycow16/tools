# Excelsior Hands

Claude's (and later Gemma's) hands on Glen's Kubuntu laptop: a tiny MCP server the Claude desktop app runs
(`~/excelsior-hands/hands.py`, registered in `~/.config/Claude/claude_desktop_config.json`). Standard library only.

Original hands (Dec 7): run_command, screenshot, click, move_mouse, type_text, press_keys, scroll (ydotool, 150% scale aware).

`hands_extra.py` (Dec 13) adds, with nothing downloaded - all Kubuntu/KDE's own tools:
- **notify** - desktop pop-up (notify-send) and/or phone ping (KDE Connect, phone must be paired)
- **clipboard_get / clipboard_set** - wl-clipboard
- **read_file / write_file** - direct, numbered lines, base64 for binary, safe swap-in writes
- **list_windows / window / wait_for_window** - KWin's own scripting over D-Bus (qdbus6): focus, close, minimise,
  maximise, restore, fullscreen, move, resize; wait for a window to open or close. Results come back through the user journal.
- **read_screen / click_text** - Tesseract OCR on a screenshot, words with click points; find and click words
- **drag** - ydotool left button down, stepped move, up

Install on the laptop: put `hands_extra.py` next to `hands.py`, run `python3 add_extras.py` (hooks it in, keeps
`hands.py.before-extras`), then restart the Claude app. Needs `wl-clipboard` and `tesseract-ocr`.
Test without restarting: pipe JSON-RPC lines into `python3 hands.py`.

`hands_more.py` (Dec 13, round 2), hooked in by `add_more.py`:
- **phone_status / phone_notifications / phone_texts / phone_send_text / phone_send_file / phone_ring** - KDE Connect over D-Bus
  (PyGObject); Glen's phone is the Pixel 10 Pro Fold (paired 13 Dec). "Jarvis" in KDE Connect is his MSI Katana, not a phone.
- **media** - playerctl (MPRIS) + wpctl system volume
- **wait_for_text** - OCR polling
- **speak** - Gemma's Chatterbox service (Tiffany's voice) on 127.0.0.1:7870 (`~/AI/gemma-voice/tts_service.py`), spd-say backup
- **record_screen** - Spectacle's own recorder wouldn't save from the background, so: fast screenshots (~2/s) stitched by ffmpeg
  into ~/Videos/Claude recordings/*.mp4

## Windows (`hands_win.py`)
Same tool names on the Windows side of the laptop. ctypes SendInput for mouse/keys, EnumWindows for windows,
PowerShell 5.1 + WinRT for screenshots, OCR (Windows.Media.Ocr), toasts, speech (System.Speech) and what's-playing
(GlobalSystemMediaTransportControls). ffmpeg from Topaz Video AI for recordings. Phone tools need KDE Connect for Windows.
Installed from Linux with `python3 install_windows_from_linux.py` (copies to C:\Users\Glen\excelsior-hands, registers in
the MSIX Claude app's settings at AppData\Local\Claude-Data\claude_*\claude_desktop_config.json, Python 3.12).
