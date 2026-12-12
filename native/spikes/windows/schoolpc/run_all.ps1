# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The school-PC kit (spec B, B04; appendix proofs §3.2): run by the owner, LOGGED IN AS A STANDARD
# USER of the school PC, from the unpacked kit (native/spikes/windows/schoolpc/README.md). No step
# needs or asks for administrator rights; an elevated or administrator account is refused, because a
# record made by one proves nothing about a school PC (the spikes refuse it too).
#
#   powershell -ExecutionPolicy Bypass -File native\spikes\windows\schoolpc\run_all.ps1
#       [-Group platform|stack|sandbox|all] [-Network online|offline|unknown] [-Seq <n>] [-NoDevice]
#
# Downloads the pinned interpreter (stack\runtime.json, sha256 checked) into
# %LOCALAPPDATA%\EduBoticsSpikes\, runs every spike whose groups.json row says it runs on a school PC,
# one after another as this user, and packs the records into one zip under the same folder.
# Windows PowerShell 5.1. Exit codes: 0 every spike ran (verdicts are in the records); 2 refused
# (administrator); 4 the interpreter could not be fetched or did not match its sha256.

[CmdletBinding()]
param(
    [ValidateSet('platform', 'stack', 'sandbox', 'all')][string]$Group = 'all',
    [ValidateSet('online', 'offline', 'unknown')][string]$Network = 'unknown',
    [int]$Seq = 1,
    [switch]$NoDevice
)

$ErrorActionPreference = 'Continue'
# Windows PowerShell 5.1 draws a progress bar per received block, which slows a download tenfold.
$ProgressPreference = 'SilentlyContinue'
Set-StrictMode -Version 2.0

$SpikeDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$RepoRoot = (Resolve-Path (Join-Path $SpikeDir '..\..\..')).Path
$Base = Join-Path $env:LOCALAPPDATA 'EduBoticsSpikes'
$Records = Join-Path $Base 'records'
$Work = Join-Path $Base 'work'

function Say([string]$text) { Write-Host ("[kit] " + $text) }

function Test-AdminAccount {
    # Elevated, or an administrator account at all (a UAC-filtered token lists the group deny-only):
    # whoami prints SIDs, which no locale translates.
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { return $true }
    $groups = (& whoami.exe /groups /fo csv 2>$null) -join "`n"
    return ($groups -match 'S-1-5-32-544')
}

function Get-Runtime([string]$Root) {
    $pin = Get-Content -Raw -LiteralPath (Join-Path $SpikeDir 'stack\runtime.json') | ConvertFrom-Json
    $dir = Join-Path $Root 'runtime'
    $python = Join-Path $dir ($pin.archive_root + '\python.exe')
    if (Test-Path -LiteralPath $python) { return $python }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $archive = Join-Path $Root $pin.file
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Say "downloading $($pin.implementation) $($pin.version) (about 22 MB)"
    Invoke-WebRequest -UseBasicParsing -Uri $pin.url -OutFile $archive
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
    if ($hash -ne $pin.sha256) { throw "the interpreter archive hashes to $hash, the pin says $($pin.sha256)" }
    & tar.exe -xzf $archive -C $dir
    if ($LASTEXITCODE -ne 0) { throw "tar.exe could not unpack the interpreter ($LASTEXITCODE)" }
    Remove-Item -LiteralPath $archive -Force
    return $python
}

function Get-KitCommit {
    $file = Join-Path $PSScriptRoot 'KIT-COMMIT'
    if (Test-Path -LiteralPath $file) { return (Get-Content -Raw -LiteralPath $file).Trim() }
    $sha = (& git -C $RepoRoot rev-parse HEAD 2>$null)
    if ($LASTEXITCODE -eq 0 -and $sha) { return ([string]$sha).Trim() }
    return ''
}

function Get-ContextFacts {
    $cv = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $defender = $null
    try { $defender = [bool](Get-MpComputerStatus -ErrorAction Stop).RealTimeProtectionEnabled } catch { $defender = $null }
    return [ordered]@{
        runner_image      = $null
        os_build          = ('10.0.{0}.{1}' -f $cv.CurrentBuildNumber, $cv.UBR)
        edition           = [string]$cv.EditionID
        defender_realtime = $defender
        commit            = (Get-KitCommit)
    }
}

# ---------------------------------------------------------------------------------------------

if (Test-AdminAccount) {
    Write-Host 'This account is an administrator (or the window runs elevated). Log in as a STANDARD school user and run the kit again.'
    exit 2
}
New-Item -ItemType Directory -Force -Path $Records, $Work | Out-Null
try { $python = Get-Runtime $Base } catch { Say "interpreter: $($_.Exception.Message)"; exit 4 }

$facts = Get-ContextFacts
$factsPath = Join-Path $Records 'context.json'
[IO.File]::WriteAllText($factsPath, ($facts | ConvertTo-Json), (New-Object System.Text.UTF8Encoding $false))
if (-not $facts.commit) { Say 'no KIT-COMMIT and no git: the records will be invalid (they must name their commit)' }

$groups = (Get-Content -Raw -LiteralPath (Join-Path $SpikeDir 'groups.json') | ConvertFrom-Json).groups
# The stack spikes first: S10 and S16 run in the stack S7 builds. The sandbox spikes (B05) last.
$order = @('stack', 'platform', 'sandbox')
if ($Group -ne 'all') { $order = @($Group) }
foreach ($g in $order) {
    foreach ($s in @($groups.$g | Where-Object { $_.runs_in -contains 'schoolpc' })) {
        $script = Join-Path $SpikeDir $s.script
        $spikeArgs = @('-I', '-X', 'utf8', $script, '--context', 'schoolpc', '--out', $Records, '--work', $Work,
                       '--facts', $factsPath, '--commit', [string]$facts.commit, '--seq', [string]$Seq)
        if ($s.spike -eq 'S11') { $spikeArgs += @('--window', 'minimised') }
        if ($s.spike -eq 'S13a') {
            $spikeArgs += @('--network', $Network)
            if (-not $NoDevice) { $spikeArgs += '--expect-device' }
        }
        Say "running $($s.spike) (up to $([int]($s.timeout_s / 60)) min)"
        & $python @spikeArgs
        Say "$($s.spike) ended with exit code $LASTEXITCODE"
    }
}

$zip = Join-Path $Base ('records-{0}.zip' -f (Get-Date -Format 'yyyyMMdd-HHmm'))
Compress-Archive -Path (Join-Path $Records '*') -DestinationPath $zip -Force
Say "records packed: $zip"
Say 'copy that zip back to the build session (no password, no account or computer name in it).'
exit 0
