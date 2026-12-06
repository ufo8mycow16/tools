# Third Moon Linux Drive - called by the uninstaller (already admin).
# Lets go of the disk, removes the log-in tasks and the settings.
# The drive letter itself vanishes at next log-in (it isn't saved by Windows).
# Windows PowerShell 5.1, plain ASCII.

. (Join-Path $PSScriptRoot 'Common.ps1')
$ErrorActionPreference = 'Continue'

Write-Log 'Uninstall started.'
& (Join-Path $PSScriptRoot 'Unmount.ps1') -AdminPart

foreach ($t in @($TM_MountTask, $TM_MapTask)) {
    Unregister-ScheduledTask -TaskName $t -Confirm:$false -ErrorAction SilentlyContinue
}
Write-Log 'Uninstall: log-in tasks removed.'

Remove-Item -Path $TM_Config -Force -ErrorAction SilentlyContinue
Write-Log 'Uninstall finished. (Log kept.)'
