# Third Moon Linux Drive - setup.
# Finds the Linux (ext4) partitions, remembers them, and sets up the two
# log-in tasks: one (as admin) hands the partition to WSL's real Linux kernel,
# the other (as Glen) gives it a drive letter in File Explorer.
# Windows PowerShell 5.1, plain ASCII.

param([switch]$Quiet)

. (Join-Path $PSScriptRoot 'Common.ps1')

# Needs admin. If started without it, ask Windows for it and run again.
if (-not (Test-Admin)) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"")
    exit
}

Write-Log 'Setup started.'

# 1. WSL present, new enough to mount disks?
$help = Invoke-Wsl @('--help')
if (-not ($help.Text -match '--mount')) {
    Write-Log 'WSL missing or too old for --mount.'
    Show-Message ("Windows' built-in Linux support (WSL) isn't installed yet, or is too old.`n`n" +
        "Open PowerShell as administrator and run:`n`n    wsl --install -d Debian`n`n" +
        "Restart if it asks, pick a username (use the same one as on your Debian install), " +
        "then run 'Linux Drive - Setup' from the Start menu again.") 'Warning'
    exit 1
}

# 2. A Linux distribution to look through. Prefer Debian.
$list = Invoke-Wsl @('-l', '-q')
# (with no distros installed, wsl -l prints a message and fails - don't read that as names)
$distros = @()
if ($list.Code -eq 0) { $distros = @($list.Lines | Where-Object { $_ -notmatch '^docker' }) }
$distro = $null
foreach ($d in $distros) { if ($d -match '^Debian') { $distro = $d; break } }
if (-not $distro -and $distros.Count -gt 0) { $distro = $distros[0] }
if (-not $distro) {
    Write-Log 'No WSL distribution installed.'
    Show-Message ("WSL is installed, but it has no Linux inside it yet.`n`n" +
        "Open PowerShell and run:`n`n    wsl --install -d Debian`n`n" +
        "Pick a username (use the same one as on your Debian install), " +
        "then run 'Linux Drive - Setup' from the Start menu again.") 'Warning'
    exit 1
}
Write-Log "Using WSL distribution '$distro'."

# 3. Find the Linux partitions.
$parts = @(Get-LinuxPartitions)
if ($parts.Count -eq 0) {
    Write-Log 'No Linux partitions found.'
    Show-Message "I couldn't find any Linux partitions on this computer." 'Warning'
    exit 1
}

$chosen = @()
if ($parts.Count -eq 1) {
    $p = $parts[0]
    $ok = Ask-YesNo ("Found one Linux partition:`n`n    $($p.SizeGB) GB on $($p.DiskName)`n`n" +
        "Give it a drive letter in File Explorer, every time you log in?")
    if ($ok) { $chosen = @($p) }
} else {
    $chosen = @($parts | Select-Object @{n='Size (GB)';e={$_.SizeGB}}, @{n='Drive';e={$_.DiskName}},
            @{n='Disk';e={$_.DiskNumber}}, @{n='Partition';e={$_.Partition}}, Key |
        Out-GridView -Title 'Pick the Linux partitions to show in File Explorer (Ctrl-click for more than one), then OK' -PassThru)
    $chosen = @($chosen | ForEach-Object { $k = $_.Key; $parts | Where-Object { $_.Key -eq $k } })
}
if ($chosen.Count -eq 0) {
    Write-Log 'Nothing chosen; setup cancelled.'
    exit 0
}

# 4. Names and drive letters. First one gets L: (for Linux) if it's free.
$used = @((Get-PSDrive -PSProvider FileSystem).Name)
$old = Read-Config
$entries = @()
$i = 0
foreach ($p in $chosen) {
    $i++
    $name = if ($i -eq 1) { 'debian' } else { "debian$i" }
    $letter = $null
    if ($old) {   # keep the letter it had before, if setup is being run again
        foreach ($e in $old.Partitions) { if ($e.Key -eq $p.Key) { $letter = $e.Letter } }
    }
    if (-not $letter) {
        foreach ($c in (@('L') + [char[]]('ZYXWVUTSRQPONMKJIHG'))) {
            $c = "$c"
            if (($used -notcontains $c) -and (($entries | ForEach-Object { $_.Letter }) -notcontains $c)) { $letter = $c; break }
        }
    }
    $label = if ($i -eq 1) { 'Debian' } else { "Debian $i" }
    $entries += [pscustomobject]@{ Key = $p.Key; Name = $name; Letter = $letter; Label = $label }
    Write-Log "Chosen: $($p.Key) ($($p.SizeGB) GB, disk $($p.DiskNumber) partition $($p.Partition)) -> $letter`: as /mnt/wsl/$name"
}

Save-Config ([pscustomobject]@{ Distro = $distro; Partitions = $entries })

# Glen's own (non-admin) log-in task must be able to write the log too.
& icacls.exe $TM_Data /grant '*S-1-5-32-545:(OI)(CI)M' | Out-Null

# 5. The two log-in tasks.
$me = "$env:USERDOMAIN\$env:USERNAME"
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable

$mountAction = New-ScheduledTaskAction -Execute $ps -Argument (
    "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $PSScriptRoot 'Mount.ps1')`"")
$mountPrincipal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Highest
Register-ScheduledTask -TaskName $TM_MountTask -Action $mountAction -Principal $mountPrincipal `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $me) -Settings $settings -Force | Out-Null

$mapAction = New-ScheduledTaskAction -Execute $ps -Argument (
    "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $PSScriptRoot 'Map.ps1')`"")
$mapPrincipal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
$mapSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName $TM_MapTask -Action $mapAction -Principal $mapPrincipal `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $me) -Settings $mapSettings -Force | Out-Null

Write-Log "Log-in tasks registered for $me."

# 6. Do it now as well, so there's no need to log out.
Stop-ScheduledTask -TaskName $TM_MountTask -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName $TM_MountTask
Start-ScheduledTask -TaskName $TM_MapTask

if (-not $Quiet) {
    $letters = ($entries | ForEach-Object { "$($_.Letter):" }) -join ', '
    Show-Message ("All set. Your Linux drive will appear in File Explorer as $letters " +
        "in a few seconds, and again every time you log in.`n`n" +
        "Before unplugging it or booting into Debian, there's no need to do anything - " +
        "but if you want to be tidy, use 'Linux Drive - Safely unmount' from the Start menu.")
}
Write-Log 'Setup finished.'
