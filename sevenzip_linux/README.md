# 7-Zip for Linux (Glen's build, Dec 2026)

The real 7-Zip windows on Linux: the **7-Zip File Manager** (browse into archives, Add / Extract / Test / Copy /
Move / Delete / Info, File > Split and Combine) and the **Add to Archive** / **Extract** dialogs, including
**Split to volumes**, passwords (AES-256), encrypted file names, SFX off.

## Install (Kubuntu)
```
sh install.sh
```
It asks for your password once, only if the wxWidgets library isn't installed yet. Then:
- Start menu: **7-Zip File Manager**
- Dolphin right-click any file or folder: **7-Zip > Add to archive...**
- Dolphin right-click an archive: **7-Zip > Open archive / Extract files... / Extract here / Extract to its own folder / Test archive**

Remove with `sh uninstall.sh`. Everything lives in `~/.local` (program in `~/.local/opt/7zip-gui`).

## What it is made of
- **Window**: 7-Zip's own Windows File Manager + GUI source, carried to Linux by the p7zip project's wxWidgets port
  (p7zip 16.02 - the last version with the windows; it called the file manager `7zFM_do_not_use` because it was
  unfinished). `patches/glen-gui.patch` makes it build on today's compilers and fixes:
  - password asked before the main window exists (opening an encrypted archive from Dolphin) aborted the program -
    the request now goes to a start-up event handler (`Dialog.cpp`, `InitWorkerEvents`);
  - "FIXME-MyLoadStringW-" messages - every string ID now falls back to 7-Zip 26.06's English text
    (`FallbackStrings.inc`, generated from the Windows `.rc` files);
  - safety: an archive can no longer create a link pointing outside the folder it's extracted to (absolute or `..`
    targets stay as small text files) - `FileDir.cpp convert_to_symlink`.
- **Engine**: current **7-Zip 26.06** as `7z.so` (zstd, RAR5, newest fixes), built with 7-Zip's own
  `Z7_USE_VIRTUAL_DESTRUCTOR_IN_IUNKNOWN` switch so the old window can load it. Checked: interface method lists and
  property numbers match between 16.02 and 26.06 (26.06 only appended). The 2016 engine is NOT used.
- `GDK_BACKEND=x11` by default (runs through XWayland on Plasma Wayland) - the wx port predates Wayland.

## Rebuild
`sh build.sh` (needs `build-essential yasm libwxgtk3.2-dev git curl`) -> `bin.new/`. Same bytes as `bin/` on Ubuntu 24.04.

## Checked here (cloud, Ubuntu 24.04, wx 3.2.4)
File Manager opens, browses into 7z archives and back up through folders; Add to Archive dialog (Split to volumes box,
encryption) and Extract dialog open and work; extract here / to own folder / add via `7zip-action`; console checks with
the 26.06 engine: split volumes + AES + header encryption round trip, zstd, RAR5, symlink guard.
NOT seen here: dialogs that pop up OVER another window (password, overwrite, copy-to) - this cloud screen draws every
GTK3 dialog-on-a-dialog black, even in a three-line plain GTK test, so they need a look on Glen's real desktop.

## Licences
7-Zip: GNU LGPL + unRAR restriction (`LICENSE-7zip.txt`). p7zip: same terms (`LICENSE-p7zip.txt`).
