# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The proof workflow's ONE administrator step on its Windows leg (spec C, C4-01;
# .github/workflows/native-proof.yml, job native-windows). It runs before anything else and does
# what needs administrator rights before the standard-user run. Here that is Windows' limit of 259
# characters for a path, which a school PC has and GitHub's image switched off (a program reads the
# switch when it starts, so it is set before the stage is unpacked), and the scratch root with its
# directories, with an explicit ACL instead of the one C:\ would hand down (there, Authenticated
# Users may modify every new folder):
#
#   <Root>\              Administrators and SYSTEM: full; Users: read and execute; nothing inherited
#   <Root>\stage\        filled by native\packaging\stage_base.ps1 (as the administrator)
#   <Root>\results\      the tests' logs and JUnit files; the runner grants the standard user Modify
#   <Root>\work\         the standard user's working files; the runner grants it Modify
#   <Root>\evidence\     what this step did, as JSON (-Evidence; read by a test in native\tests)
#
# The two-account probe (spec C, C4-08a, owner R17): two local standard users, made here and deleted
# again, try what they can do to each other's calibration in a kit root that the product's own
# installer step made (native\tests\tools\kit_acl_probe.py). It runs with the runner image's own
# Python, because there is no stage yet; the passwords go over stdin and into no file. What it found
# is "kit_probe" in the evidence; native\tests\test_kit_acl_two_accounts.py judges it. A probe that
# cannot run is written down there as well and never stops the leg.
#
# Later packages EXTEND this script for what else needs administrator rights before the
# standard-user run; each writes its evidence into the same JSON. The workflow is never edited for it.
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

function New-ProbePassword {
    # 24 characters of four classes from the OS's CSPRNG, as run_proof_as_standard_user.ps1 makes them.
    $sets = @('ABCDEFGHJKLMNPQRSTUVWXYZ', 'abcdefghijkmnopqrstuvwxyz', '23456789', '#+-=?@_')
    $all = -join $sets
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $bytes = New-Object byte[] 24
    $rng.GetBytes($bytes)
    $rng.Dispose()
    $chars = for ($i = 0; $i -lt 24; $i++) { $set = if ($i -lt 4) { $sets[$i] } else { $all }; $set[$bytes[$i] % $set.Length] }
    return (-join $chars)
}

function Invoke-KitProbe {
    # What kit_acl_probe.py said, with the two accounts' SIDs; or why it could not run.
    $names = @('ebprobea', 'ebprobeb')
    $given = @()
    $sids = @()
    try {
        $python = Get-Command python.exe -ErrorAction Stop | Select-Object -First 1
        foreach ($name in $names) {
            Remove-LocalUser -Name $name -ErrorAction SilentlyContinue
            $password = New-ProbePassword
            if ($env:GITHUB_ACTIONS -eq 'true') { Write-Host "::add-mask::$password" }
            $secure = ConvertTo-SecureString -String $password -AsPlainText -Force
            New-LocalUser -Name $name -Password $secure -AccountNeverExpires -PasswordNeverExpires `
                -Description 'EduBotics kit probe (temporary)' -ErrorAction Stop | Out-Null
            Add-LocalGroupMember -SID $UsersGroup -Member $name -ErrorAction SilentlyContinue
            $sid = (Get-LocalUser -Name $name).SID.Value
            $sids += $sid
            $given += @($name, $sid, $password)
        }
        $probe = Join-Path $PSScriptRoot '..\tests\tools\kit_acl_probe.py'
        $said = $given | & $python.Source -I -X utf8 $probe (Join-Path $env:ProgramData 'EduBoticsKitProbe') 2>&1
        $code = $LASTEXITCODE
        $json = @($said | Where-Object { $_ -is [string] -and $_.StartsWith('{') }) | Select-Object -Last 1
        if ($code -ne 0 -or -not $json) { throw ("exit code {0}: {1}" -f $code, (($said | Out-String).Trim())) }
        return [ordered]@{ accounts = $sids; python = [string]$python.Version; said = ($json | ConvertFrom-Json) }
    } catch {
        return [ordered]@{ accounts = $sids; error = $_.Exception.Message }
    } finally {
        foreach ($name in $names) { Remove-LocalUser -Name $name -ErrorAction SilentlyContinue }
    }
}

if (-not (Test-Elevated)) { Write-Error 'prepare_windows_leg.ps1 sets ACLs: run it elevated (the GitHub runner is).'; exit 2 }

try {
    $Root = [IO.Path]::GetFullPath($Root)
    if (Test-Path -LiteralPath $Root) { throw "$Root exists already: the leg starts from a fresh root" }
    New-Item -ItemType Directory -Force -Path $Root | Out-Null
    & icacls.exe $Root /inheritance:r /grant:r ("*{0}:(OI)(CI)F" -f $Administrators) ("*{0}:(OI)(CI)F" -f $System) ("*{0}:(OI)(CI)RX" -f $UsersGroup) /Q
    if ($LASTEXITCODE -ne 0) { throw "icacls could not set the ACL of $Root ($LASTEXITCODE)" }

    $fileSystem = 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem'
    Set-ItemProperty -LiteralPath $fileSystem -Name LongPathsEnabled -Value 0 -Type DWord -ErrorAction Stop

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
        long_paths  = (Get-ItemProperty -LiteralPath $fileSystem).LongPathsEnabled
        os_build    = ('10.0.{0}.{1}' -f $cv.CurrentBuildNumber, $cv.UBR)
        edition     = [string]$cv.EditionID
        runner      = [ordered]@{ image_os = [string]$env:ImageOS; image_version = [string]$env:ImageVersion }
        kit_probe   = Invoke-KitProbe
        prepared_utc = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    }
    if ($record.kit_probe.Contains('error')) { Say "the two-account probe could not run: $($record.kit_probe.error)" }
    [IO.File]::WriteAllText($Evidence, ($record | ConvertTo-Json -Depth 6), (New-Object System.Text.UTF8Encoding $false))
    Say "prepared $Root ($($Directories -join ', ')); evidence $Evidence"
} catch {
    Say "failed: $($_.Exception.Message)"
    exit 1
}
exit 0
