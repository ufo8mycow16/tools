# YouTube Music Desktop App - Third Moon edition

Glen, Dec 2026. The upstream ytmdesktop v2 (development branch, 2.1.0, GPL-3.0) with one change:
**on Linux it borrows the Google sign-in from Chromium (Third Moon)**, so there's no Google login page.

- Every launch, `src/main/browsersignin.ts` reads the browser's Google/YouTube cookies with yt-dlp's
  cookie reader (handles KWallet / GNOME keyring) and copies them into the YTM view's session,
  before YouTube Music loads (hooked in `src/main/index.ts` just before `createView()`).
- It follows the browser: account switch or sign-out there carries over on next launch.
  If the browser can't be read, the app keeps the login it already has.
- Defaults: browser `chromium`, profile `~/.config/tm-chromium`. Override with env vars
  `YTMD_BROWSER` (any yt-dlp browser name), `YTMD_BROWSER_PROFILE`, or `YTMD_BROWSER_SIGNIN=0` to turn it off.
- Needs `python3` + `yt-dlp` installed (Kubuntu: `apt install yt-dlp`).

## Build (Glen's laptop, Kubuntu 26.04)
    sudo apt install nodejs npm && sudo npm i -g pnpm@12.8.1
    pnpm install
    pnpm make --targets @electron-forge/maker-deb
    sudo apt install ./out/make/deb/x64/youtube-music-desktop-app_2.1.0_amd64.deb

`pnpm typecheck` shows a few errors in upstream's Last.fm/companion code; they don't stop the build.
