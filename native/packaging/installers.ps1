# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Makes the two installers out of an app that is ready (spec C, C7-01): the launcher is compiled, and installer\native_setup.iss
# twice. build.ps1 calls it; so do the tests of the installer, on a small app that unpacks in a second.
#
#   installers.ps1 -App <app folder> -Python <a Python 3.13> -Output <folder> [-Version <x.y.z>] [-Only User|Machine] [-Fast]
#
# -Version is the app's own unless a test gives another. -Fast packs badly and quickly. Inno Setup has to be the version
# innosetup.pin names, and the script asks it itself: another one may lay another uninstaller into a school's PC.
#
# Windows PowerShell 5.1. Exit codes: 0 made; 1 refused or failed (the reason is printed).

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$App,
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$Output,
    [string]$Version = '',
    [ValidateSet('', 'User', 'Machine')][string]$Only = '',
    [switch]$Fast
)

$ErrorActionPreference = 'Continue'
Set-StrictMode -Version 2.0
$Packaging = $PSScriptRoot

function Say([string]$text) { Write-Host ("[installers] " + $text) }

try {
    $iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    if (-not (Test-Path -LiteralPath $iscc)) { throw 'this machine has no Inno Setup 6' }
    $inno = (Get-Content -Raw -LiteralPath (Join-Path $Packaging 'innosetup.pin') | ConvertFrom-Json).version
    $studio = & (Join-Path $Packaging 'visual_studio.ps1')
    if (-not $studio) { throw 'this machine has no Visual Studio with the C++ tools' }
    if (-not $Version) { $Version = (Get-Content -Raw -LiteralPath (Join-Path $App 'build.json') | ConvertFrom-Json).version }

    $work = Join-Path $Output 'launcher'
    New-Item -ItemType Directory -Force -Path $work | Out-Null
    & $Python -X utf8 -I (Join-Path $Packaging 'handed_on.py') --version $Version $work
    if ($LASTEXITCODE -ne 0) { throw "handed_on.py failed ($LASTEXITCODE)" }
    $source = Join-Path $Packaging 'launcher'
    $icon = (Join-Path $App 'host\EduBotics.ico').Replace('\', '\\')
    # The static C runtime (/MT), and libraries out of System32 alone: it has to run where nothing else does.
    $lines = @('@echo off', "call `"$studio\VC\Auxiliary\Build\vcvars64.bat`" >nul || exit /b 1", "cd /d `"$work`"",
        "rc /nologo /I . /I `"$source`" /DICON_FILE=\`"$icon\`" /fo EduBotics.res `"$source\launcher.rc`" || exit /b 1",
        "cl /nologo /O1 /GS /MT /W4 /WX /utf-8 /I . `"$source\launcher.c`" EduBotics.res /Fe:EduBotics.exe /link /SUBSYSTEM:WINDOWS /MANIFEST:NO /DEPENDENTLOADFLAG:0x800 user32.lib shell32.lib")
    [IO.File]::WriteAllLines((Join-Path $work 'make.cmd'), [string[]]$lines, (New-Object System.Text.UTF8Encoding $false))
    & cmd.exe /d /c "chcp 65001 >nul & `"$work\make.cmd`""
    if ($LASTEXITCODE -ne 0) { throw "the launcher does not compile ($LASTEXITCODE)" }
    $launcher = Join-Path $work 'EduBotics.exe'

    $files = @(Get-ChildItem -Recurse -File -Force -LiteralPath $App)
    $needs = 10 + [math]::Ceiling((($files | Measure-Object -Property Length -Sum).Sum + 4096 * $files.Count) / 1MB)        # a file ends in a cluster of its own
    $given = @("/DInnoSetup=$inno", "/DNeedsMB=$needs", "/DApp=$App", "/DLauncher=$launcher", "/DOutput=$Output", "/DHandedOn=$work")
    if ($Fast) { $given += '/DFast' }
    if ($env:EDUBOTICS_SIGN_CMD) {
        & (Join-Path $Packaging 'sign.ps1') -Folder $work
        if ($LASTEXITCODE -ne 0) { throw "the launcher could not be signed ($LASTEXITCODE)" }
        $given += @('/DSigned', "/Sedubotics=powershell.exe -NoProfile -ExecutionPolicy Bypass -File `$q$Packaging\sign.ps1`$q -File `$f")
    }
    foreach ($kind in @('User', 'Machine')) {
        if ($Only -and $Only -ne $kind) { continue }
        $begun = Get-Date
        $these = if ($kind -eq 'Machine') { $given + '/DMachine' } else { $given }
        & $iscc /Qp @these (Join-Path $Packaging 'installer\native_setup.iss')
        if ($LASTEXITCODE -ne 0) { throw "the installer ($kind) does not compile ($LASTEXITCODE)" }
        Say ("EduBotics_Setup_{0}.exe after {1} s" -f $kind, [math]::Round(((Get-Date) - $begun).TotalSeconds))
    }
} catch {
    Say "refused: $($_.Exception.Message)"
    exit 1
}
exit 0
