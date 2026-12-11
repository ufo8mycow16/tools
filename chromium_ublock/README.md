# Chromium (Third Moon) - Chromium with the FULL uBlock Origin

Glen, Dec 2026. Google removed Manifest V2 (the extension system the full uBlock Origin needs) from
Chrome/Chromium in versions 150-151 and pulled MV2 extensions from the Web Store on 31 Aug 2026. Only
uBlock Origin *Lite* works in stock Chromium now.

What we found (Chromium 154.0.8037.154): Google never removed the MV2 *engine* - blocking webRequest,
persistent background pages and the MV2 entries in `_permission_features.json` are all still there,
because Chromium's own tests still use them. What blocks MV2 is one gate:
`ShouldDisableLegacyExtensions()` in `extensions/browser/manifest_v2_handler.cc` (true unless a test
flips `g_allow_mv2_for_testing`). `patches/0001-keep-manifest-v2.patch` makes it false, makes
`manifest_v2_util::IsExtensionAffected` say no extension is affected (no "unsupported" banners on
chrome://extensions) and drops the unpacked-MV2 deprecation warning. Three files, 7 lines.

Brave does something similar (re-adds removed code for 4 extensions). If a future Chromium deletes
the engine itself, these patches won't be enough - check `git apply --check` and the files above first.

## Also in the build
- `proprietary_codecs` + `ffmpeg_branding="Chrome"`: H.264/AAC etc. like Chrome.
- `enable_widevine` + WidevineCdm copied from Chrome's .deb (`get_extras.sh`): Netflix/Stan/Disney+.
- `use_vaapi` + launcher `--enable-features=AcceleratedVideoDecodeLinuxGL,...`: hardware video decode.
- No Google API keys: no Google sync/sign-in, no Safe Browsing lookups.
- uBlock Origin (latest gorhill release .crx, id fkgkibajhfbepljeaefdnfnegdcjomkh) preinstalled via
  `/opt/tm-chromium/extensions/<id>.json` (Chromium's external-extension folder = <app dir>/extensions).
  Chromium installs it on first start; updates come from a new package.

## Steps (Glen's laptop, ~110 GB free needed)
1. `fetch.sh` - source at TAG (default 154.0.8037.154), ~28 GB, ~15 min.
2. `get_extras.sh` - latest uBlock Origin .crx + WidevineCdm.
3. `build.sh` - applies patches, writes args.gn, builds (`chrome chrome_sandbox`; ~72k steps).
   Run it detached (setsid nohup) - the PC-link background jobs get killed after an hour.
4. `package.sh` - `~/chromium-build/out/tm-chromium_<ver>-1_amd64.deb`.
5. Afterwards delete `~/chromium-build/chromium` (source + build, the big part); keep the .deb.

Notes: the first sync moved two conflicting folders to `_bad_scm` (dawn's directx-shader-compiler,
speedometer v3.1) - not needed for a Linux build. `safe_browsing_mode = 0` breaks gn (test targets
need it), so it's left at the default.
