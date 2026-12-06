# Third Moon Linux Drive - install without an .exe.
# Right-click this file -> Run with PowerShell. It asks for admin, copies the
# scripts to Program Files, adds the Start menu shortcuts, then runs Setup.
# Windows PowerShell 5.1, plain ASCII.

$ErrorActionPreference = 'Stop'

$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"")
    exit
}

$src = Join-Path $PSScriptRoot 'scripts'
if (-not (Test-Path (Join-Path $src 'Setup.ps1'))) { $src = $PSScriptRoot }   # scripts next to this file
$dest = Join-Path $env:ProgramFiles 'Third Moon Interactive\Linux Drive'
New-Item -ItemType Directory -Path $dest -Force | Out-Null
foreach ($f in @('Common.ps1','Setup.ps1','Mount.ps1','Map.ps1','MountNow.ps1','Unmount.ps1','Uninstall.ps1')) {
    Copy-Item -Path (Join-Path $src $f) -Destination $dest -Force
}
# Files from the internet are marked as such; clear that so Windows runs them quietly.
Get-ChildItem $dest -Filter *.ps1 | Unblock-File

$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$menu = Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs\Third Moon Interactive'
New-Item -ItemType Directory -Path $menu -Force | Out-Null
$shell = New-Object -ComObject WScript.Shell
function Add-Shortcut($name, $script, $icon) {
    $l = $shell.CreateShortcut((Join-Path $menu "$name.lnk"))
    $l.TargetPath = $ps
    $l.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $dest $script)`""
    $l.IconLocation = "$env:SystemRoot\System32\imageres.dll,$icon"
    $l.Save()
}
Add-Shortcut 'Linux Drive - Mount now'       'MountNow.ps1'  30
Add-Shortcut 'Linux Drive - Safely unmount'  'Unmount.ps1'   31
Add-Shortcut 'Linux Drive - Setup'           'Setup.ps1'     109
Add-Shortcut 'Linux Drive - Uninstall'       'Uninstall.ps1' 89
$l = $shell.CreateShortcut((Join-Path $menu 'Linux Drive - Log.lnk'))
$l.TargetPath = "$env:SystemRoot\notepad.exe"
$l.Arguments = "`"$env:ProgramData\Third Moon Interactive\Linux Drive\log.txt`""
$l.Save()

& (Join-Path $dest 'Setup.ps1')
