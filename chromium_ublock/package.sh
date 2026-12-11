#!/bin/bash
# 4. Package the build as tm-chromium_<ver>-1_amd64.deb in ~/chromium-build/out.
#    Installs to /opt/tm-chromium alongside any other browser; own profile in ~/.config/tm-chromium.
set -e
R=~/chromium-build/chromium/src/out/Release
VER=$(cd ~/chromium-build/chromium/src && python3 -c "import re;t=open('chrome/VERSION').read();d=dict(l.split('=') for l in t.split());print('{MAJOR}.{MINOR}.{BUILD}.{PATCH}'.format(**d))")
B=~/chromium-build/pkg; rm -rf $B
APP=$B/opt/tm-chromium
mkdir -p $APP $B/DEBIAN $B/usr/bin $B/usr/share/applications
cd $R
cp -a chrome chrome_crashpad_handler icudtl.dat *.pak locales $APP/
for f in v8_context_snapshot.bin snapshot_blob.bin libEGL.so libGLESv2.so libvk_swiftshader.so vk_swiftshader_icd.json libvulkan.so.1 libqt5_shim.so libqt6_shim.so xdg-mime xdg-settings MEIPreload PrivacySandboxAttestationsPreloaded; do
  [ -e "$f" ] && cp -a "$f" $APP/
done
cp chrome_sandbox $APP/chrome-sandbox
strip $APP/chrome $APP/chrome_crashpad_handler 2>/dev/null || true
cp -a ~/chromium-build/widevine/WidevineCdm $APP/
# Full uBlock Origin, installed automatically on first start (Chromium's external-extension folder,
# <app dir>/extensions/<id>.json). The id comes from the author's signing key in the .crx.
mkdir -p $APP/extensions
CRX=$(ls ~/chromium-build/ubo/uBlock0_*.chromium.crx | head -1)
cp "$CRX" $APP/extensions/ublock-origin.crx
UBOVER=$(basename "$CRX" | sed 's/uBlock0_\(.*\)\.chromium\.crx/\1/')
cat > $APP/extensions/fkgkibajhfbepljeaefdnfnegdcjomkh.json <<J
{ "external_crx": "/opt/tm-chromium/extensions/ublock-origin.crx", "external_version": "$UBOVER" }
J
for s in 16 24 32 48 64 128 256; do
  f=~/chromium-build/chromium/src/chrome/app/theme/chromium/product_logo_$s.png
  [ -f $f ] && install -Dm644 $f $B/usr/share/icons/hicolor/${s}x${s}/apps/tm-chromium.png
done
cat > $B/usr/bin/tm-chromium <<'L'
#!/bin/bash
exec /opt/tm-chromium/chrome --class=tm-chromium \
  --user-data-dir="$HOME/.config/tm-chromium" \
  --enable-features=AcceleratedVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxZeroCopyGL,VaapiIgnoreDriverChecks \
  "$@"
L
chmod 755 $B/usr/bin/tm-chromium
cat > $B/usr/share/applications/tm-chromium.desktop <<'D'
[Desktop Entry]
Type=Application
Name=Chromium (Third Moon)
GenericName=Web Browser
Comment=Chromium with the full uBlock Origin built in
Exec=tm-chromium %U
Icon=tm-chromium
Terminal=false
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
StartupNotify=true
StartupWMClass=tm-chromium
D
SIZE=$(du -sk $B/opt $B/usr | awk '{s+=$1} END{print s}')
cat > $B/DEBIAN/control <<C
Package: tm-chromium
Version: $VER-1
Section: web
Priority: optional
Architecture: amd64
Maintainer: Third Moon Interactive <braddonautomart@bigpond.com>
Installed-Size: $SIZE
Depends: libgtk-3-0t64 | libgtk-3-0, libnss3, libasound2t64 | libasound2, libgbm1, libxkbcommon0
Description: Chromium (Third Moon) - with the full uBlock Origin
 Chromium $VER built to keep supporting Manifest V2 extensions, with the full
 uBlock Origin installed, all video formats, Widevine and hardware video decoding.
C
printf '#!/bin/sh\nset -e\nchown root:root /opt/tm-chromium/chrome-sandbox\nchmod 4755 /opt/tm-chromium/chrome-sandbox\ncommand -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true\ncommand -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true\nexit 0\n' > $B/DEBIAN/postinst
chmod 755 $B/DEBIAN/postinst
mkdir -p ~/chromium-build/out
dpkg-deb --root-owner-group -Zxz --build $B ~/chromium-build/out/tm-chromium_${VER}-1_amd64.deb
rm -rf $B
ls -la ~/chromium-build/out/
