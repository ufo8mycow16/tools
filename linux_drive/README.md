# Third Moon Linux Drive

Gives a Debian (ext4) partition a drive letter in Windows File Explorer, with full
read and write, every time Glen logs in. Built for his laptop's Debian drive (Dec 2026).

It is not a homemade filesystem driver: those need Microsoft signing and a bug
could corrupt the Debian drive. Instead it uses WSL, Windows' own Linux support,
so the real Linux kernel reads and writes the ext4. All this tool does is the
plumbing around it.

## What it does
- **Setup** finds Linux partitions by partition type (GPT Linux filesystem, or MBR 0x83).
  It remembers each one by its partition GUID, so it survives disk renumbering,
  then registers two log-in tasks.
- **At log-in, as admin** (`Mount.ps1`): `wsl --mount \\.\PHYSICALDRIVEn --partition p
  --type ext4 --name debian`. It then runs `sleep infinity` in the distro to keep WSL
  awake, because WSL detaches the disk when it goes idle.
- **At log-in, as Glen** (`Map.ps1`): waits for `\\wsl.localhost\<distro>\mnt\wsl\debian`,
  names it "Debian" (MountPoints2 `_LabelFromReg`), and maps it to `L:`.
  If L: is taken, it uses the next free letter.
- **Start menu** (Third Moon Interactive): Mount now, Safely unmount, Setup
  (to choose again), Log.
- Log: `C:\ProgramData\Third Moon Interactive\Linux Drive\log.txt`.

## Needs
- Windows 11 with WSL2 and one distro, preferably Debian (`wsl --install -d Debian`).
  Use the same username as on the real Debian, so the WSL user is uid 1000,
  matches the owner of Glen's files, and can write them.
- Fast Startup off. The Third Moon Boot Installer already turns it off.
- The disk can't be in use by Windows: only Linux partitions on it.

## Build
`makensis installer.nsi` -> `Third Moon Linux Drive Installer.exe` (unsigned, so
SmartScreen asks: More info -> Run anyway).

## Not yet checked on a real machine
- This was written without a Windows machine, and the scripts were checked by hand
  (no PowerShell here). If something fails, read log.txt first.
- `--partition` uses Windows' partition number. It matches the Linux order for
  normal GPT disks.
- Two partitions on the same disk: the second `wsl --mount` may refuse,
  because the disk is already attached. Untested.
