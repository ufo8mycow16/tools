# Third Moon Linux Drive - runs at log-in as Glen (not admin), via scheduled task.
# Waits for the Linux partition to be mounted, then gives it a drive letter
# and a friendly name in File Explorer.
# Windows PowerShell 5.1, plain ASCII.

. (Join-Path $PSScriptRoot 'Common.ps1')
$ErrorActionPreference = 'Continue'

$cfg = Read-Config
if (-not $cfg) { Write-Log 'Map: no config - run setup first.'; exit 1 }
$distro = $cfg.Distro

function Get-MappedPath([string]$letter) {
    $d = Get-PSDrive -Name $letter -PSProvider FileSystem -ErrorAction SilentlyContinue
    if ($d -and $d.DisplayRoot) { return $d.DisplayRoot }
    if ($d) { return $d.Root }
    return $null
}

foreach ($e in $cfg.Partitions) {
    $share = Get-SharePath $distro $e.Name

    # Wait up to 5 minutes for the admin task to finish mounting.
    $ready = $false
    for ($t = 0; $t -lt 60; $t++) {
        if (Test-Path -LiteralPath (Join-Path $share '.')) {
            if (@(Get-ChildItem -LiteralPath $share -Force -ErrorAction SilentlyContinue).Count -gt 0) { $ready = $true; break }
        }
        Start-Sleep -Seconds 5
    }
    if (-not $ready) { Write-Log "Map: $share never appeared; no drive letter given."; continue }

    # Friendly name in File Explorer.
    $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\MountPoints2\' + ($share -replace '\\', '#')
    try {
        if (-not (Test-Path $key)) { New-Item -Path $key -Force | Out-Null }
        Set-ItemProperty -Path $key -Name '_LabelFromReg' -Value $e.Label
    } catch { Write-Log "Map: couldn't set the drive's name: $($_.Exception.Message)" }

    # Use the saved letter, unless something else has taken it.
    $letter = $e.Letter
    $current = Get-MappedPath $letter
    if ($current -and ($current.TrimEnd('\') -ieq $share)) {
        Write-Log "Map: $letter`: already points at $share."
        continue
    }
    if ($current) {
        $used = @((Get-PSDrive -PSProvider FileSystem).Name)
        $letter = $null
        foreach ($c in [char[]]'ZYXWVUTSRQPONMKJIHG') { if ($used -notcontains "$c") { $letter = "$c"; break } }
        Write-Log "Map: $($e.Letter): is taken by $current; using $letter`: this time."
        if (-not $letter) { Write-Log 'Map: no free drive letters!'; continue }
    }

    $out = & net.exe use "$letter`:" $share /persistent:no 2>&1
    if ($LASTEXITCODE -eq 0) { Write-Log "Map: $letter`: -> $share" }
    else { Write-Log "Map: net use failed for $letter`: -> $share : $($out -join ' ')" }
}
