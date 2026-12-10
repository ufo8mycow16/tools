#!/bin/sh
# Removes Glen's 7-Zip for Linux (leaves the wxWidgets library - other programs may use it).
rm -rf "$HOME/.local/opt/7zip-gui"
rm -f "$HOME/.local/bin/7zFM" "$HOME/.local/bin/7zG" "$HOME/.local/bin/7zip-action"
rm -f "$HOME/.local/share/applications/7zip-fm.desktop"
rm -f "$HOME/.local/share/kio/servicemenus/7zip-fm.desktop" "$HOME/.local/share/kio/servicemenus/7zip-fm-archive.desktop"
rm -f "$HOME/.local/share/icons/hicolor/48x48/apps/7zip-fm.png" "$HOME/.local/share/icons/hicolor/128x128/apps/7zip-fm.png"
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
(kbuildsycoca6 >/dev/null 2>&1 || kbuildsycoca5 >/dev/null 2>&1 || true)
echo "7-Zip for Linux removed."
