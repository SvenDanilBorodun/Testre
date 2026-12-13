# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The proof workflow's ONE administrator step on its Windows leg (spec C, C4-01;
# .github/workflows/native-proof.yml, job native-windows). It runs before anything else and does
# what needs administrator rights before the standard-user run. Here that is only the scratch
# root and its directories, with an explicit ACL instead of the one C:\ would hand down (there,
# Authenticated Users may modify every new folder):
#
#   <Root>\              Administrators and SYSTEM: full; Users: read and execute; nothing inherited
#   <Root>\stage\        filled by native\packaging\stage_base.ps1 (as the administrator)
#   <Root>\results\      the tests' logs and JUnit files; the runner grants the standard user Modify
#   <Root>\work\         the standard user's working files; the runner grants it Modify
#   <Root>\evidence\     what this step did, as JSON (-Evidence; read by a test in native\tests)
#
# Later packages EXTEND this script for what else needs administrator rights before the
# standard-user run (C4-08a: the two-account kit probe, owner R17); each writes its evidence into
# the same JSON. The workflow is never edited for it.
#
#   prepare_windows_leg.ps1 [-Root C:\ebproof] [-Evidence <file>]
#
# Windows PowerShell 5.1, elevated. Exit codes: 0 prepared; 1 failed; 2 not elevated.

[CmdletBinding()]
param(
    [string]$Root = (Join-Path $env:SystemDrive 'ebproof'),
    [string]$Evidence = ''
)

$ErrorActionPreference = 'Continue'
Set-StrictMode -Version 2.0

$Directories = @('stage', 'results', 'work', 'evidence')
# By SID, so a German or any other localised Windows grants the same groups.
$Administrators = 'S-1-5-32-544'
$System = 'S-1-5-18'
$UsersGroup = 'S-1-5-32-545'

function Say([string]$text) { Write-Host ("[prepare] " + $text) }

function Test-Elevated {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Elevated)) { Write-Error 'prepare_windows_leg.ps1 sets ACLs: run it elevated (the GitHub runner is).'; exit 2 }

try {
    $Root = [IO.Path]::GetFullPath($Root)
    if (Test-Path -LiteralPath $Root) { throw "$Root exists already: the leg starts from a fresh root" }
    New-Item -ItemType Directory -Force -Path $Root | Out-Null
    & icacls.exe $Root /inheritance:r /grant:r ("*{0}:(OI)(CI)F" -f $Administrators) ("*{0}:(OI)(CI)F" -f $System) ("*{0}:(OI)(CI)RX" -f $UsersGroup) /Q
    if ($LASTEXITCODE -ne 0) { throw "icacls could not set the ACL of $Root ($LASTEXITCODE)" }

    $dirs = [ordered]@{}
    foreach ($name in $Directories) {
        $path = Join-Path $Root $name
        New-Item -ItemType Directory -Force -Path $path | Out-Null
        $dirs[$name] = $path
    }
    if (-not $Evidence) { $Evidence = Join-Path $dirs['evidence'] 'windows-leg.json' }

    $cv = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $acl = (& icacls.exe $Root | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw "icacls could not read the ACL of $Root ($LASTEXITCODE)" }
    $record = [ordered]@{
        schema      = 'edubotics-windows-leg/1'
        step        = 'prepare_windows_leg'
        elevated    = $true
        root        = $Root
        directories = $dirs
        root_acl    = $acl
        os_build    = ('10.0.{0}.{1}' -f $cv.CurrentBuildNumber, $cv.UBR)
        edition     = [string]$cv.EditionID
        runner      = [ordered]@{ image_os = [string]$env:ImageOS; image_version = [string]$env:ImageVersion }
        prepared_utc = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    }
    [IO.File]::WriteAllText($Evidence, ($record | ConvertTo-Json -Depth 4), (New-Object System.Text.UTF8Encoding $false))
    Say "prepared $Root ($($Directories -join ', ')); evidence $Evidence"
} catch {
    Say "failed: $($_.Exception.Message)"
    exit 1
}
exit 0
