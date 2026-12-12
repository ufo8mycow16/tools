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
