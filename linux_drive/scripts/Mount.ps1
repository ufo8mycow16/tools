# Third Moon Linux Drive - runs at log-in as admin (scheduled task).
# Hands each chosen Linux partition to WSL's real Linux kernel, then keeps WSL
# awake: if WSL goes idle it shuts down and the drive would disappear.
# Windows PowerShell 5.1, plain ASCII.

. (Join-Path $PSScriptRoot 'Common.ps1')
$ErrorActionPreference = 'Continue'

$cfg = Read-Config
if (-not $cfg) { Write-Log 'Mount: no config - run setup first.'; exit 1 }
$distro = $cfg.Distro

$any = $false
foreach ($e in $cfg.Partitions) {
    if (Test-Mounted $distro $e.Name) {
        Write-Log "Mount: /mnt/wsl/$($e.Name) already mounted."
        $any = $true
        continue
    }
    $p = Find-PartitionByKey $e.Key
    if (-not $p) {
        Write-Log "Mount: partition $($e.Key) not found (drive unplugged?). Skipped."
        continue
    }
    $disk = "\\.\PHYSICALDRIVE$($p.DiskNumber)"
    $r = Invoke-Wsl @('--mount', $disk, '--partition', "$($p.Partition)", '--type', 'ext4', '--name', $e.Name)
    if ($r.Code -ne 0) { Write-Log "Mount: wsl --mount said: $($r.Text)" }
    if (Test-Mounted $distro $e.Name) {
        Write-Log "Mount: disk $($p.DiskNumber) partition $($p.Partition) mounted at /mnt/wsl/$($e.Name)."
        $any = $true
    } else {
        Write-Log "Mount: FAILED for disk $($p.DiskNumber) partition $($p.Partition): $($r.Text)"
    }
}

if (-not $any) { Write-Log 'Mount: nothing mounted; not keeping WSL awake.'; exit 1 }

# Keep WSL running for as long as Glen is logged in. This blocks on purpose;
# the task has no time limit. 'Safely unmount' stops this task.
Write-Log 'Mount: keeping WSL awake.'
& wsl.exe -d $distro -u root --exec sleep infinity
Write-Log 'Mount: keep-awake ended.'
