#!/bin/sh
# Glen's 7-Zip for Linux - installer (Kubuntu / Ubuntu / Debian).
# Puts 7-Zip File Manager + the Add/Extract windows in your menu and on Dolphin's right-click menu.
# Everything goes in your home folder; the only system change is the one wxWidgets library (needs your password once).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
LIB="$HOME/.local/opt/7zip-gui"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
MENUS="$HOME/.local/share/kio/servicemenus"
ICONS="$HOME/.local/share/icons/hicolor"

echo "== 7-Zip for Linux: installing"

# 1. the one library the windows need (wxWidgets 3.2 for GTK3)
if ! ldconfig -p 2>/dev/null | grep -q 'libwx_gtk3u_core-3.2.so'; then
  echo
  echo "The 7-Zip windows need the wxWidgets library from Kubuntu's own software store."
  echo "Your password will be asked for now, to install it (only this once)."
  echo
  sudo apt-get update -qq || true
  sudo apt-get install -y libwxgtk3.2-1t64 2>/dev/null || sudo apt-get install -y libwxgtk3.2-1
fi

# 2. the program files
mkdir -p "$LIB" "$BIN" "$APPS" "$MENUS" "$ICONS/48x48/apps" "$ICONS/128x128/apps"
rm -rf "$LIB"
cp -r "$HERE/bin" "$LIB"
chmod 755 "$LIB" "$LIB/7zFM" "$LIB/7zG" "$LIB/7z" "$LIB/7z.so"

# 3. commands (7zFM, 7zG, 7zip-action)
for p in 7zFM 7zG; do
  cat > "$BIN/$p" <<EOF
#!/bin/sh
export GDK_BACKEND="\${GDK_BACKEND:-x11}"
exec "$LIB/$p" "\$@"
EOF
  chmod 755 "$BIN/$p"
done
cp "$HERE/7zip-action" "$BIN/7zip-action"; chmod 755 "$BIN/7zip-action"

# 4. icon + start menu entry
cp "$HERE/icons/7zip-48.png"  "$ICONS/48x48/apps/7zip-fm.png"
cp "$HERE/icons/7zip-128.png" "$ICONS/128x128/apps/7zip-fm.png"
ARCHIVES="application/x-7z-compressed;application/zip;application/x-rar;application/vnd.rar;application/x-tar;application/gzip;application/x-gzip;application/x-compressed-tar;application/x-bzip2;application/x-bzip2-compressed-tar;application/x-xz;application/x-xz-compressed-tar;application/zstd;application/x-zstd-compressed-tar;application/x-lzma;application/x-cd-image;application/vnd.ms-cab-compressed;application/x-arj;application/x-lha;application/x-cpio;application/x-rpm;application/vnd.debian.binary-package;application/x-iso9660-image;application/x-apple-diskimage;"
cat > "$APPS/7zip-fm.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=7-Zip File Manager
GenericName=Archive Manager
Comment=7-Zip 26.06 - open, browse, extract, add, split and test archives
Exec=$BIN/7zip-action open %f
Icon=7zip-fm
Terminal=false
Categories=Utility;Archiving;Compression;Qt;
MimeType=$ARCHIVES
EOF

# 5. Dolphin right-click menu (Plasma 5 and 6)
cat > "$MENUS/7zip-fm.desktop" <<EOF
[Desktop Entry]
Type=Service
X-KDE-ServiceTypes=KonqPopupMenu/Plugin
MimeType=all/all;
Actions=add;
X-KDE-Submenu=7-Zip
Icon=7zip-fm
X-KDE-Priority=TopLevel

[Desktop Action add]
Name=Add to archive...
Icon=7zip-fm
Exec=$BIN/7zip-action add %F
EOF
cat > "$MENUS/7zip-fm-archive.desktop" <<EOF
[Desktop Entry]
Type=Service
X-KDE-ServiceTypes=KonqPopupMenu/Plugin
MimeType=$ARCHIVES
Actions=open;extract;here;folder;test;
X-KDE-Submenu=7-Zip
Icon=7zip-fm
X-KDE-Priority=TopLevel

[Desktop Action open]
Name=Open archive
Icon=7zip-fm
Exec=$BIN/7zip-action open %f

[Desktop Action extract]
Name=Extract files...
Icon=7zip-fm
Exec=$BIN/7zip-action extract %F

[Desktop Action here]
Name=Extract here
Icon=7zip-fm
Exec=$BIN/7zip-action here %F

[Desktop Action folder]
Name=Extract to its own folder
Icon=7zip-fm
Exec=$BIN/7zip-action folder %F

[Desktop Action test]
Name=Test archive
Icon=7zip-fm
Exec=$BIN/7zip-action test %F
EOF
chmod 755 "$MENUS/7zip-fm.desktop" "$MENUS/7zip-fm-archive.desktop"   # Plasma 6 only runs executable service menus

# 6. let Plasma notice
update-desktop-database "$APPS" >/dev/null 2>&1 || true
gtk-update-icon-cache -q "$ICONS" >/dev/null 2>&1 || true
(kbuildsycoca6 >/dev/null 2>&1 || kbuildsycoca5 >/dev/null 2>&1 || true)

echo
echo "Done. Look for '7-Zip File Manager' in your menu, or right-click a file in Dolphin -> 7-Zip."
