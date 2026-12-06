# Third Moon Linux Drive - shared bits used by every script.
# Windows PowerShell 5.1. Keep this file plain ASCII.

$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'   # makes wsl.exe print normal text instead of UTF-16

$TM_Data   = Join-Path $env:ProgramData 'Third Moon Interactive\Linux Drive'
$TM_Config = Join-Path $TM_Data 'config.json'
$TM_Log    = Join-Path $TM_Data 'log.txt'
$TM_MountTask = 'Third Moon Linux Drive - Mount'
$TM_MapTask   = 'Third Moon Linux Drive - Drive letter'
$TM_Title  = 'Third Moon Linux Drive'

# Linux filesystem partition type (GPT) and the old MBR type 0x83
$TM_LinuxGpt = '{0fc63daf-8483-4772-8e79-3d69d8477de4}'
$TM_LinuxMbr = 131

function Write-Log([string]$msg) {
    try {
        if (-not (Test-Path $TM_Data)) { New-Item -ItemType Directory -Path $TM_Data -Force | Out-Null }
        $line = '{0}  [{1}]  {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $env:USERNAME, $msg
        Add-Content -Path $TM_Log -Value $line -Encoding ASCII
        # keep the log from growing forever
        $f = Get-Item $TM_Log
        if ($f.Length -gt 1MB) {
            $keep = Get-Content $TM_Log -Tail 2000
            Set-Content -Path $TM_Log -Value $keep -Encoding ASCII
        }
    } catch { }
}

function Show-Message([string]$text, [string]$kind = 'Information') {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($text, $TM_Title, 'OK', $kind)
}

function Ask-YesNo([string]$text) {
    Add-Type -AssemblyName System.Windows.Forms
    $r = [System.Windows.Forms.MessageBox]::Show($text, $TM_Title, 'YesNo', 'Question')
    return ($r -eq 'Yes')
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# Run wsl.exe and return its output as clean text lines.
function Invoke-Wsl([string[]]$wslArgs) {
    # In PowerShell 5.1 a native program's error text becomes an error record;
    # with 'Stop' that would end the script, so relax it in here only.
    $ErrorActionPreference = 'Continue'
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
        return [pscustomobject]@{ Code = 9009; Lines = @(); Text = 'wsl.exe not found' }
    }
    $out = & wsl.exe @wslArgs 2>&1
    $code = $LASTEXITCODE
    $lines = @()
    foreach ($o in $out) {
        $s = ("$o" -replace "`0", '').Trim()
        if ($s -ne '') { $lines += $s }
    }
    return [pscustomobject]@{ Code = $code; Lines = $lines; Text = ($lines -join ' ') }
}

function Read-Config {
    if (-not (Test-Path $TM_Config)) { return $null }
    return (Get-Content $TM_Config -Raw | ConvertFrom-Json)
}

function Save-Config($cfg) {
    if (-not (Test-Path $TM_Data)) { New-Item -ItemType Directory -Path $TM_Data -Force | Out-Null }
    $cfg | ConvertTo-Json -Depth 5 | Set-Content -Path $TM_Config -Encoding ASCII
}

# All Linux partitions Windows can see, with a key that survives disk renumbering.
function Get-LinuxPartitions {
    $found = @()
    foreach ($p in (Get-Partition -ErrorAction SilentlyContinue)) {
        $isLinux = $false
        if ($p.GptType -and ($p.GptType.ToLower() -eq $TM_LinuxGpt)) { $isLinux = $true }
        if ($p.MbrType -and ($p.MbrType -eq $TM_LinuxMbr)) { $isLinux = $true }
        if (-not $isLinux) { continue }
        $disk = Get-Disk -Number $p.DiskNumber
        if ($p.Guid) { $key = 'guid:' + $p.Guid.ToLower() }
        else         { $key = 'mbr:' + $disk.UniqueId + ':' + $p.Offset }
        $found += [pscustomobject]@{
            Key        = $key
            DiskNumber = $p.DiskNumber
            Partition  = $p.PartitionNumber
            SizeGB     = [math]::Round($p.Size / 1GB)
            DiskName   = $disk.FriendlyName
        }
    }
    return $found
}

# Find a saved partition again by its key (disk numbers can change between boots).
function Find-PartitionByKey([string]$key) {
    foreach ($p in (Get-LinuxPartitions)) {
        if ($p.Key -eq $key) { return $p }
    }
    return $null
}

function Test-Mounted([string]$distro, [string]$name) {
    $r = Invoke-Wsl @('-d', $distro, '-u', 'root', '--exec', 'mountpoint', '-q', "/mnt/wsl/$name")
    return ($r.Code -eq 0)
}

function Get-SharePath([string]$distro, [string]$name) {
    return "\\wsl.localhost\$distro\mnt\wsl\$name"
}
