# Third Moon Linux Drive - "Mount now" from the Start menu.
# Runs the same two log-in tasks straight away, without logging out.
# Windows PowerShell 5.1, plain ASCII.

param([switch]$AdminPart)

. (Join-Path $PSScriptRoot 'Common.ps1')

if ($AdminPart) {
    Stop-ScheduledTask -TaskName $TM_MountTask -ErrorAction SilentlyContinue
    Start-ScheduledTask -TaskName $TM_MountTask
    exit 0
}

if (-not (Read-Config)) {
    Show-Message "Linux Drive isn't set up yet. Run 'Linux Drive - Setup' from the Start menu." 'Warning'
    exit 1
}

Write-Log 'Mount now: requested.'
# Starting the mount task needs admin; Windows will ask.
try {
    $p = Start-Process powershell.exe -Verb RunAs -Wait -PassThru -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden',
        '-File', "`"$PSCommandPath`"", '-AdminPart')
} catch {
    Write-Log 'Mount now: admin permission refused.'
    exit 1
}
# The drive letter is Glen's own, so this part runs as him.
& (Join-Path $PSScriptRoot 'Map.ps1')
