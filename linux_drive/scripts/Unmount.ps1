# Third Moon Linux Drive - "Safely unmount" from the Start menu.
# Removes the drive letter, then (as admin) lets WSL go to sleep and hands the
# disk back to Windows. It comes back at next log-in, or with "Mount now".
# Windows PowerShell 5.1, plain ASCII.

param([switch]$AdminPart, [switch]$Quiet)

. (Join-Path $PSScriptRoot 'Common.ps1')
$ErrorActionPreference = 'Continue'

$cfg = Read-Config
if (-not $cfg) { exit 0 }

if ($AdminPart) {
    Stop-ScheduledTask -TaskName $TM_MountTask -ErrorAction SilentlyContinue
    $disks = @()
    foreach ($e in $cfg.Partitions) {
        $p = Find-PartitionByKey $e.Key
        if ($p -and ($disks -notcontains $p.DiskNumber)) { $disks += $p.DiskNumber }
    }
    foreach ($d in $disks) {
        $r = Invoke-Wsl @('--unmount', "\\.\PHYSICALDRIVE$d")
        Write-Log "Unmount: disk $d -> $($r.Text)"
    }
    exit 0
}

# 1. Drop the drive letters (these belong to Glen's own session).
foreach ($e in $cfg.Partitions) {
    $share = Get-SharePath $cfg.Distro $e.Name
    foreach ($d in (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue)) {
        if ($d.DisplayRoot -and ($d.DisplayRoot.TrimEnd('\') -ieq $share)) {
            & net.exe use "$($d.Name):" /delete /y 2>&1 | Out-Null
            Write-Log "Unmount: removed $($d.Name):"
        }
    }
}

# 2. Admin part: stop keeping WSL awake and detach the disk. Windows will ask.
try {
    Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
        '-File', "`"$PSCommandPath`"", '-AdminPart') | Out-Null
} catch {
    Write-Log 'Unmount: admin permission refused; drive letter removed only.'
    exit 1
}

if (-not $Quiet) {
    Show-Message ("Your Linux drive is safely unmounted.`n`n" +
        "It comes back next time you log in, or straight away with 'Linux Drive - Mount now'.")
}
