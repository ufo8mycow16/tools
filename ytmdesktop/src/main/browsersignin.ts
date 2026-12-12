import { session } from "electron";
import { execFile } from "node:child_process";
import os from "node:os";
import path from "node:path";
import log from "electron-log";

// Third Moon: borrow the Google sign-in from the user's browser (Linux only).
// Every launch, the Google/YouTube cookies are read from the browser profile
// (via yt-dlp's cookie reader, which handles KWallet / GNOME keyring decryption)
// and copied into the YTM view's session. If the browser is signed out, so is the app.
//
// Browser profile: $YTMD_BROWSER_PROFILE, default ~/.config/tm-chromium (Chromium (Third Moon)).
// Browser kind:    $YTMD_BROWSER, default "chromium" (any name yt-dlp knows: chrome, firefox, ...).

const PY_READER = `
import json, os, sys
from yt_dlp.cookies import extract_cookies_from_browser
class Q:
    def debug(self, *a, **k): pass
    def info(self, *a, **k): pass
    def warning(self, *a, **k): pass
    def error(self, m, *a, **k): print(m, file=sys.stderr)
jar = extract_cookies_from_browser(sys.argv[1], profile=sys.argv[2], logger=Q())
out = []
for c in jar:
    d = c.domain.lstrip(".")
    if not (d == "google.com" or d.endswith(".google.com") or d == "youtube.com" or d.endswith(".youtube.com")):
        continue
    out.append({"name": c.name, "value": c.value, "domain": c.domain, "path": c.path or "/",
                "secure": bool(c.secure), "httpOnly": bool(c.has_nonstandard_attr("HttpOnly")),
                "expires": c.expires})
print(json.dumps(out))
`;

type BrowserCookie = {
  name: string;
  value: string;
  domain: string;
  path: string;
  secure: boolean;
  httpOnly: boolean;
  expires: number | null;
};

function readBrowserCookies(browser: string, profile: string): Promise<BrowserCookie[]> {
  return new Promise((resolve, reject) => {
    execFile("python3", ["-c", PY_READER, browser, profile], { timeout: 20000, maxBuffer: 16 * 1024 * 1024 }, (err, stdout, stderr) => {
      if (err) return reject(new Error(`${err.message} ${stderr}`.trim()));
      try {
        resolve(JSON.parse(stdout));
      } catch (e) {
        reject(e);
      }
    });
  });
}

function isGoogleDomain(domain: string) {
  const d = domain.replace(/^\./, "");
  return d === "google.com" || d.endsWith(".google.com") || d === "youtube.com" || d.endsWith(".youtube.com");
}

export async function importBrowserSignIn(partition: string) {
  if (process.platform !== "linux") return;
  if (process.env.YTMD_BROWSER_SIGNIN === "0") return;

  const browser = process.env.YTMD_BROWSER || "chromium";
  const profile = process.env.YTMD_BROWSER_PROFILE || path.join(os.homedir(), ".config", "tm-chromium");

  let cookies: BrowserCookie[];
  try {
    cookies = await readBrowserCookies(browser, profile);
  } catch (e) {
    // Can't read the browser (not installed, keyring locked, yt-dlp missing): keep whatever login the app already has
    log.warn(`Browser sign-in: couldn't read cookies from ${browser} (${profile}): ${e}`);
    return;
  }

  const signedIn = cookies.some(c => c.name === "SID" || c.name === "__Secure-1PSID");
  const ses = session.fromPartition(partition);

  // Clear the app's own Google/YouTube cookies so it follows the browser exactly (account switches, sign-outs)
  const existing = await ses.cookies.get({});
  await Promise.all(
    existing
      .filter(c => c.domain && isGoogleDomain(c.domain))
      .map(c => {
        const host = (c.domain ?? "").replace(/^\./, "");
        return ses.cookies.remove(`https://${host}${c.path ?? "/"}`, c.name).catch(() => {});
      })
  );

  if (!signedIn) {
    log.info("Browser sign-in: browser isn't signed into Google, app signed out to match");
    await ses.cookies.flushStore();
    return;
  }

  let ok = 0;
  for (const c of cookies) {
    const host = c.domain.replace(/^\./, "");
    const details: Electron.CookiesSetDetails = {
      url: `${c.secure ? "https" : "http"}://${host}${c.path}`,
      name: c.name,
      value: c.value,
      path: c.path,
      secure: c.secure,
      httpOnly: c.httpOnly,
      sameSite: c.secure ? "no_restriction" : "unspecified"
    };
    // __Host- cookies must not carry a domain; host-only cookies (no leading dot) shouldn't either
    if (!c.name.startsWith("__Host-") && c.domain.startsWith(".")) details.domain = c.domain;
    if (c.expires) details.expirationDate = c.expires;
    try {
      await ses.cookies.set(details);
      ok++;
    } catch (e) {
      log.warn(`Browser sign-in: couldn't set cookie ${c.name} for ${c.domain}: ${e}`);
    }
  }
  await ses.cookies.flushStore();
  log.info(`Browser sign-in: copied ${ok}/${cookies.length} Google cookies from ${browser}`);
}
