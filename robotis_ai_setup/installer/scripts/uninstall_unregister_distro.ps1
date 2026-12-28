# uninstall_unregister_distro.ps1 — the uninstaller's guarded removal of THIS
# Windows account's EduBotics environment (Phase 0, release 2.41.5).
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
# Proprietary and confidential. Licensed under the EduBotics End-User Licence Agreement; see LICENSE at the repository root.
#
# WHO RUNS IT. The uninstaller (robotis_ai_setup.iss CurUninstallStepChanged),
# only after ConfirmDistroWipe's „Ja" (default „Nein"; a silent uninstall never
# asks and never runs it). Elevated, as the Windows account that confirmed the
# UAC prompt: that account's HKCU registration is the one WSL acts on.
#
# WHY A SCRIPT. Until 2.41.5 the .iss ran WSL's unregister itself. WSL deletes a
# registration's disk on unregister under the CALLER's token (LxssUserSession.cpp,
# UnregisterDistribution), and an elevated caller may delete any disk whose DACL
# grants Administrators — another account's datasets, when the registration
# points at a disk that is not this account's own (the state the shared
# ProgramData folder of every release before 2.41.5 can leave behind). This
# script unregisters only what Resolve-UnregisterPermission (wsl_distro_state.ps1,
# the importer's rule) allows: a disk proven missing (nothing to delete), or a
# disk proven this account's (owner SID = this account's SID). Anything else —
# another owner, an owner that cannot be read, Administratoren or SYSTEM as the
# owner — is kept, with one line naming the file. WSL that does not answer is
# never unregistered.
#
# THE ANSWER. 0 only when the environment was removed, else 1: the uninstaller
# then says that nothing was deleted, and goes on. The decision and its
# reason go to the console (hidden under the uninstaller) and, best effort, to
# %ProgramData%\EduBotics\logs\install_diagnostics.log — only when that folder
# exists: this script never creates it (its ACL is set by the install scripts,
# see install_prerequisites.ps1).

param(
    [string]$DistroName = "EduBotics"
)

$ErrorActionPreference = "Continue"

$REMOVED_DE = "EduBotics-Umgebung dieses Windows-Kontos entfernt."
$KEPT_NOT_OURS_DE = "Die EduBotics-Umgebung wird nicht entfernt: Ihre Festplattendatei {datei} gehört nicht nachweislich zu diesem Windows-Konto."
$WSL_UNRESPONSIVE_DE = "WSL antwortet nicht — die EduBotics-Umgebung wird nicht entfernt."
$NOTHING_TO_REMOVE_DE = "Für dieses Windows-Konto ist keine EduBotics-Umgebung eingerichtet — es gibt nichts zu entfernen."
$HELPER_MISSING_DE = "Die EduBotics-Umgebung wird nicht entfernt: die Datei wsl_distro_state.ps1 der Deinstallation fehlt."
$REMOVE_FAILED_DE = "Die EduBotics-Umgebung konnte nicht entfernt werden (WSL meldet Code {code})."
$UNKNOWN_PATH_DE = "(unbekannt)"

$removed = $false

$DiagLog = ""
if ($env:ProgramData) {
    $DiagLog = Join-Path $env:ProgramData "EduBotics\logs\install_diagnostics.log"
}

function Write-Line {
    param([string]$Text)
    Write-Host $Text
    if (-not $DiagLog) { return }
    try {
        if (Test-Path -LiteralPath (Split-Path -Parent $DiagLog)) {
            Add-Content -LiteralPath $DiagLog -Value $Text -ErrorAction Stop
        }
    } catch { }
}

function Remove-OwnEnvironment {
    $disk = @{ Path = ""; State = "Unknown"; BasePath = "" }
    $owner = @{ Readable = $false; Sid = ""; Name = "" }
    $ownership = "Unknown"
    $elevated = $true
    $permission = "Refuse"
    try {
        $disk = Get-EduBoticsDistroDisk -DistroName $DistroName
        if ($disk.State -ne "Missing") { $owner = Get-EduBoticsDiskOwner -Path $disk.Path }
        $ownership = Resolve-DiskOwnership -CurrentSid (Get-EduBoticsCurrentUserSid) -Owner $owner
        $elevated = Test-EduBoticsElevated
        $permission = Resolve-UnregisterPermission -DiskState $disk.State -Ownership $ownership -Elevated $elevated
    } catch {
        $permission = "Refuse"
    }
    $facts = "Festplattendatei der Umgebung: {0} (Zustand: {1}, Besitz: {2}, Besitzer: {3}, Administrator: {4})"
    Write-Line ($facts -f $disk.Path, $disk.State, $ownership, $owner.Name, $elevated)
    if ($permission -ne "Allow") {
        $datei = [string]$disk.Path
        if (-not $datei) { $datei = [string]$disk.BasePath }
        if (-not $datei) { $datei = $UNKNOWN_PATH_DE }
        Write-Line $KEPT_NOT_OURS_DE.Replace("{datei}", $datei)
        return
    }
    wsl --unregister $DistroName *>$null
    $rc = $LASTEXITCODE
    if ($rc -eq 0) {
        $script:removed = $true
        Write-Line $REMOVED_DE
    } else {
        Write-Line $REMOVE_FAILED_DE.Replace("{code}", [string]$rc)
    }
}

if ($DiagLog) {
    try {
        if (Test-Path -LiteralPath (Split-Path -Parent $DiagLog)) {
            Add-Content -LiteralPath $DiagLog -Value ("`n=== {0} uninstall_unregister_distro ===" -f (Get-Date).ToString("o")) -ErrorAction Stop
        }
    } catch { }
}

# Dot-sourced SOFTLY, Test-Path first (Controlled Folder Access can leave a
# partially copied {app}\scripts). Without every function it provides, nothing
# is unregistered: the rule lives there.
$distroHelper = Join-Path $PSScriptRoot 'wsl_distro_state.ps1'
$distroHelperOk = $false
if (Test-Path -LiteralPath $distroHelper) {
    try {
        . $distroHelper
        $distroHelperOk = $true
    } catch {
        $distroHelperOk = $false
    }
}
foreach ($fn in @("Get-EduBoticsDistroRegistration", "Get-EduBoticsDistroDisk", "Get-EduBoticsDiskOwner",
                  "Get-EduBoticsCurrentUserSid", "Test-EduBoticsElevated", "Resolve-DiskOwnership",
                  "Resolve-UnregisterPermission")) {
    if (-not (Get-Command $fn -CommandType Function -ErrorAction SilentlyContinue)) { $distroHelperOk = $false }
}

if (-not $distroHelperOk) {
    Write-Line $HELPER_MISSING_DE
} else {
    $registration = "Unresponsive"
    try {
        $registration = Get-EduBoticsDistroRegistration -DistroName $DistroName
    } catch {
        $registration = "Unresponsive"
    }
    switch ($registration) {
        "Registered" { Remove-OwnEnvironment }
        "Absent" { Write-Line $NOTHING_TO_REMOVE_DE }
        default { Write-Line $WSL_UNRESPONSIVE_DE }
    }
}

if (-not $removed) { exit 1 }
exit 0
