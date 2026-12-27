# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Builds the native app out of this checkout's HEAD (spec C, C7-01): one app, two installers.
#
#   build.ps1 -Output <empty or new folder> [-Channel <owner/name>] [-FirmwareFile <image>]
#
#   <Output>\app-<version>\      the app, as stage_base.ps1, stage_sandbox.py, stage_host.py, fetch_firmware.py and
#                                stage_app.py make it; app_source_parity.py then holds it to HEAD
#   <Output>\build-times.json    how long each step took, the size and the number of files
#
# The page is built with the variables of the environment that its Dockerfile takes too (REACT_APP_CLOUD_API_URL,
# REACT_APP_SUPABASE_URL, REACT_APP_SUPABASE_ANON_KEY). A build of a tag asks release_gate.py first and stops for each of its
# reasons; any other build is a trial. Everything that is fetched is held to a hash: python.pin, the locks, jdk.pin,
# webview2.pin, package-lock.json, firmware.pin; Microsoft's C++ runtime comes from this machine's Visual Studio, held to
# vcruntime.pin.
#
# Needs Windows with Visual Studio's C++ tools, Node, git, and a Python for the question before the first step. Windows
# PowerShell 5.1. Exit codes: 0 built; 1 refused or failed (the reason is printed).

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Output,
    [string]$Channel = '',
    [string]$FirmwareFile = ''
)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
Set-StrictMode -Version 2.0

$Packaging = $PSScriptRoot
$Repo = [IO.Path]::GetFullPath((Join-Path $Packaging '..\..'))
$Page = Join-Path $Repo 'physical_ai_tools\physical_ai_manager'
$Times = [ordered]@{}

function Say([string]$text) { Write-Host ("[build] " + $text) }

function Step([string]$Name, [scriptblock]$Does) {
    Say $Name
    $begun = Get-Date
    $global:LASTEXITCODE = 0
    & $Does | ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) { throw "$Name failed ($LASTEXITCODE)" }
    $Times[$Name] = [math]::Round(((Get-Date) - $begun).TotalSeconds, 1)
}

function Invoke-Page {
    # The Dockerfile's build of the page for students, with the packages package-lock.json names.
    $env:REACT_APP_MODE = 'student'
    $env:REACT_APP_ALLOWED_POLICIES = 'act'
    $env:REACT_APP_BUILD_ID = (& git -C $Repo rev-parse --short HEAD)
    foreach ($name in @('REACT_APP_CLOUD_API_URL', 'REACT_APP_SUPABASE_URL', 'REACT_APP_SUPABASE_ANON_KEY')) {
        if (-not [Environment]::GetEnvironmentVariable($name)) { throw "$name is empty: the page would be a white one" }
    }
    Push-Location $Page
    try {
        & npm.cmd ci --no-audit --no-fund 2>&1 | ForEach-Object { "$_" }
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed ($LASTEXITCODE)" }
        & npm.cmd run build 2>&1 | ForEach-Object { "$_" }
        if ($LASTEXITCODE -ne 0) { throw "the page does not build ($LASTEXITCODE)" }
    } finally { Pop-Location }
    $said = '{{"buildId":"{0}","builtAt":"{1}"}}' -f $env:REACT_APP_BUILD_ID, [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    [IO.File]::WriteAllText((Join-Path $Page 'build\version.json'), $said + "`n", (New-Object System.Text.UTF8Encoding $false))
}

function Get-VisualStudio {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    $found = (& $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | Out-String).Trim()
    if (-not $found) { throw 'this machine has no Visual Studio with the C++ tools' }
    return $found
}

try {
    $Output = [IO.Path]::GetFullPath($Output)
    if ((Test-Path -LiteralPath $Output) -and @(Get-ChildItem -Force -LiteralPath $Output).Count -gt 0) { throw "$Output is not empty" }
    New-Item -ItemType Directory -Force -Path $Output | Out-Null
    if ($env:GITHUB_REF -like 'refs/tags/*') {
        Step 'the release gate' { & python -I (Join-Path $Packaging 'release_gate.py') $env:GITHUB_REF.Substring(10) }
    }
    $version = (Get-Content -Raw -LiteralPath (Join-Path $Repo 'VERSION')).Trim()
    $app = Join-Path $Output "app-$version"
    $studio = Get-VisualStudio
    $redist = Join-Path $studio (Get-Content -Raw -LiteralPath (Join-Path $Packaging 'vcruntime.pin') | ConvertFrom-Json).folder

    Step 'the interpreter and its packages' { & (Join-Path $Packaging 'stage_base.ps1') -Destination $app }
    $python = Join-Path $app 'python\python.exe'
    Step 'the sandbox' { & $python -X utf8 -I (Join-Path $Packaging 'stage_sandbox.py') --destination (Join-Path $app 'sandbox') --python (Join-Path $app 'python') }
    Step 'the window' { & $python -X utf8 -I (Join-Path $Packaging 'stage_host.py') --destination (Join-Path $app 'host') }
    Step 'the page' { Invoke-Page }
    Step 'the firmware' {
        $firmware = @('--stage', $app, '--channel', $Channel)
        if ($FirmwareFile) { $firmware += @('--file', $FirmwareFile) }
        & $python -X utf8 -I (Join-Path $Packaging 'fetch_firmware.py') @firmware
    }
    Step 'the app' { & $python -X utf8 -I (Join-Path $Packaging 'stage_app.py') --stage $app --page (Join-Path $Page 'build') --redist $redist }
    Step 'the same as HEAD' { & $python -X utf8 -I (Join-Path $Packaging 'app_source_parity.py') $app }

    $files = @(Get-ChildItem -Recurse -File -Force -LiteralPath $app)
    $record = [ordered]@{ version = $version; seconds = $Times; files = $files.Count
        megabytes = [math]::Round(($files | Measure-Object -Property Length -Sum).Sum / 1e6) }
    [IO.File]::WriteAllText((Join-Path $Output 'build-times.json'), ($record | ConvertTo-Json -Depth 4), (New-Object System.Text.UTF8Encoding $false))
    Say "built $app"
} catch {
    Say "refused: $($_.Exception.Message)"
    exit 1
}
exit 0
