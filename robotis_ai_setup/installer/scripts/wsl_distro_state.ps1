# wsl_distro_state.ps1 — "is the EduBotics distro registered?" with THREE answers.
#
# Dot-source it (do NOT run it standalone):
#     . (Join-Path $PSScriptRoot 'wsl_distro_state.ps1')
#     switch (Get-EduBoticsDistroRegistration -DistroName "EduBotics") { ... }
#
# Returns exactly one of:
#   "Registered"   — wsl listed it (or a listing that failed is contradicted by
#                    nothing: see below).
#   "Absent"       — wsl answered and did not list it, wsl said it has no
#                    distributions at all, or wsl did not answer but the
#                    per-user registration store has no such distro.
#   "Unresponsive" — wsl did not answer AND the registration store either names
#                    the distro or cannot be read. WSL is not answering; the
#                    distro may well exist.
#
# WHY THREE (2026-09-07 German school PC). Every reader used to collapse "wsl
# --list failed" into "not registered". On a PC whose Windows VM service was
# down, `wsl --list --quiet` failed, the GUI routed into a finalize that ran
# `wsl --import` (HCS_E_SERVICE_NOT_AVAILABLE), and „Arme scannen" told the
# student „Die EduBotics-WSL-Umgebung ist nicht registriert. Bitte den Installer
# erneut ausführen." — minutes before the same machine answered with the distro
# present. "WSL is not answering" must never be reported as "missing", never
# start an import and never reach `wsl --unregister`.
#
# THE REGISTRY IS THE TIE-BREAKER, NOT THE PRIMARY. WSL keeps per-user
# registrations under HKCU\Software\Microsoft\Windows\CurrentVersion\Lxss\{GUID}
# with a DistributionName value — the store `wsl --list` itself reads. It is
# consulted ONLY when the listing failed, because a failed listing on a fresh PC
# (zero distros: store WSL exits non-zero with Wsl/WSL_E_DEFAULT_DISTRO_NOT_FOUND,
# inbox WSL with a localized sentence and no token) is indistinguishable from a
# broken WSL by exit code alone, and matching the localized sentence is the
# mistake this codebase keeps deleting. A missing Lxss key is "no distros" (read
# fine); any other registry error is "cannot tell". HKCU is per Windows account,
# exactly like `wsl --list` — an elevated finalize run by a DIFFERENT admin sees
# that admin's hive either way (see the finalize marker's `user=` contract).
#
# TWIN: gui/app/wsl_bridge.py::resolve_distro_registration makes the same
# decision for the GUI (lower-cased words); both are driven over one input table
# by tests/test_installer_pwsh_executed.py::DistroRegistrationExecutedTest.
#
# CALLER CONTRACT — mirrors wsl_docker_ready.ps1:
#   * Keep $ErrorActionPreference = "Continue"; this file never assigns it.
#   * No `exit`, no `throw`: it returns a word.
#   * One native call (`wsl --list --quiet`), stderr merged and NULs stripped
#     (wsl.exe writes BOM-less UTF-16LE to a pipe). The disk helpers at the
#     bottom use cmdlets and .NET only.
#
# THE DISK HELPERS (Phase 0, release 2.41.5). Which file a registration's disk
# is, whether it is there, and whose it is. WSL deletes a registration's disk on
# `wsl --unregister` under the CALLER's token (LxssUserSession.cpp,
# UnregisterDistribution), so an elevated unregister of a registration that
# points at another account's disk deletes that account's data; the importer
# therefore unregisters only through Resolve-UnregisterPermission's rule. The
# GUI's twins (wsl_bridge.py::lxss_disk_path for Resolve-LxssDiskPath, disk_state
# for Get-EduBoticsDistroDisk's three words) come with its missing-disk check,
# a later release.

# Registry facts: @{ Readable = [bool]; Names = [string[]] }.
function Get-LxssDistroNames {
    $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
    $subkeys = @()
    try {
        $subkeys = @(Get-ChildItem -LiteralPath $key -ErrorAction Stop)
    } catch [System.Management.Automation.ItemNotFoundException] {
        # No Lxss key at all: nothing has ever been registered for this account.
        return @{ Readable = $true; Names = @() }
    } catch {
        return @{ Readable = $false; Names = @() }
    }
    $names = @()
    foreach ($sub in $subkeys) {
        try {
            $name = $sub.GetValue('DistributionName')
            if ($name) { $names += [string]$name }
        } catch { }
    }
    return @{ Readable = $true; Names = $names }
}

# Pure: the three-way decision over already-gathered facts.
function Resolve-DistroRegistration {
    param(
        [string]$DistroName,
        [bool]$ListRan,
        [int]$ListExitCode,
        [string]$ListText,
        [bool]$RegistryReadable,
        [string[]]$RegistryNames
    )
    $listed = $false
    if ($ListRan -and $ListText) {
        foreach ($line in ($ListText -split "`r?`n")) {
            if (($line -replace "`0", "").Trim() -eq $DistroName) { $listed = $true; break }
        }
    }
    if ($listed) { return "Registered" }
    if ($ListRan -and $ListExitCode -eq 0) { return "Absent" }
    # wsl did not produce a listing. It may still have said something DEFINITE:
    # the store build's "no distributions at all" carries an ASCII code token
    # (whitespace/NUL-stripped, like virtualization_ready.ps1's classifier).
    $flat = ([string]$ListText -replace '[\s\x00]', '')
    if ($flat -like '*WSL_E_DEFAULT_DISTRO_NOT_FOUND*') { return "Absent" }
    if ($RegistryReadable) {
        if (@($RegistryNames) -contains $DistroName) { return "Unresponsive" }
        return "Absent"
    }
    return "Unresponsive"
}

function Get-EduBoticsDistroRegistration {
    param(
        [string]$DistroName = "EduBotics"
    )
    $listText = ""
    $listRc = -1
    $listRan = $false
    try {
        $listText = ((wsl --list --quiet 2>&1 | Out-String -Width 4096) -replace "`0", "")
        $listRc = $LASTEXITCODE
        $listRan = $true
    } catch {
        # wsl.exe missing (WSL never installed) or not invokable.
        $listRan = $false
    }
    $registry = Get-LxssDistroNames
    return (Resolve-DistroRegistration -DistroName $DistroName -ListRan $listRan `
        -ListExitCode $listRc -ListText $listText `
        -RegistryReadable $registry.Readable -RegistryNames $registry.Names)
}

# ── The registration's disk ─────────────────────────────────────────────────

# This account's registration of $DistroName in the per-user store:
# @{ Readable; Found; BasePath; VhdFileName }. The same Get-ChildItem +
# .GetValue reads as Get-LxssDistroNames; names compared case-insensitively.
function Get-LxssDistroEntry {
    param(
        [string]$DistroName = "EduBotics"
    )
    $none = @{ Readable = $true; Found = $false; BasePath = ""; VhdFileName = "" }
    $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
    $subkeys = @()
    try {
        $subkeys = @(Get-ChildItem -LiteralPath $key -ErrorAction Stop)
    } catch [System.Management.Automation.ItemNotFoundException] {
        return $none
    } catch {
        return @{ Readable = $false; Found = $false; BasePath = ""; VhdFileName = "" }
    }
    foreach ($sub in $subkeys) {
        $name = ""
        try { $name = [string]$sub.GetValue('DistributionName') } catch { $name = "" }
        if (-not $name -or ($name -ne $DistroName)) { continue }
        $base = ""
        $vhd = ""
        try { $base = [string]$sub.GetValue('BasePath') } catch { $base = "" }
        try { $vhd = [string]$sub.GetValue('VhdFileName') } catch { $vhd = "" }
        return @{ Readable = $true; Found = $true; BasePath = $base; VhdFileName = $vhd }
    }
    return $none
}

# Pure: BasePath (as WSL stores it, `\\?\C:\…` or `\\?\UNC\srv\…` or plain) +
# VhdFileName -> the disk's path; "" when BasePath is blank. A blank or absent
# VhdFileName is WSL's own default, ext4.vhdx: WSL reads the value with that
# default and writes it only when a name was given (DistributionRegistration),
# so an older registration may lack it. Read as an unknown path instead, an
# un-elevated rebuild passed the unregister gate with the owner unknown, and
# WSL then deleted BasePath\ext4.vhdx whoever owned it.
function Resolve-LxssDiskPath {
    param(
        [string]$BasePath,
        [string]$VhdFileName
    )
    if ([string]::IsNullOrWhiteSpace($BasePath)) { return "" }
    $vhd = [string]$VhdFileName
    if ([string]::IsNullOrWhiteSpace($vhd)) { $vhd = 'ext4.vhdx' }
    $b = [string]$BasePath
    if ($b.StartsWith('\\?\UNC\', [System.StringComparison]::OrdinalIgnoreCase)) {
        $b = '\\' + $b.Substring(8)
    } elseif ($b.StartsWith('\\?\')) {
        $b = $b.Substring(4)
    }
    $b = $b.TrimEnd([char[]]@('\', '/'))
    return ($b + '\' + $vhd)
}

# @{ Path; State; BasePath }, State = "Present" | "Missing" | "Unknown".
# "Missing" needs PROOF: Get-Item reports the item not found AND .NET's
# GetAttributes reports the file or its folder not found. Any other outcome — an
# unreadable store, a blank path, access denied, a drive that is not there — is
# "Unknown", and Unknown is never treated as missing. (Windows PowerShell's file
# provider may report an inaccessible file as „does not exist"; GetAttributes
# keeps access denied apart.)
function Get-EduBoticsDistroDisk {
    param(
        [string]$DistroName = "EduBotics"
    )
    $entry = Get-LxssDistroEntry -DistroName $DistroName
    $base = [string]$entry.BasePath
    $path = ""
    if ($entry.Readable -and $entry.Found) {
        $path = Resolve-LxssDiskPath -BasePath $entry.BasePath -VhdFileName $entry.VhdFileName
    }
    if (-not $path) { return @{ Path = ""; State = "Unknown"; BasePath = $base } }
    $notFound = $false
    try {
        $null = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        return @{ Path = $path; State = "Present"; BasePath = $base }
    } catch [System.Management.Automation.ItemNotFoundException] {
        $notFound = $true
    } catch {
        return @{ Path = $path; State = "Unknown"; BasePath = $base }
    }
    $state = "Unknown"
    if ($notFound) {
        $full = $path
        try { $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($path) } catch { $full = $path }
        try {
            $null = [System.IO.File]::GetAttributes($full)
            $state = "Present"
        } catch [System.IO.FileNotFoundException] {
            $state = "Missing"
        } catch [System.IO.DirectoryNotFoundException] {
            $state = "Missing"
        } catch {
            $state = "Unknown"
        }
    }
    return @{ Path = $path; State = $state; BasePath = $base }
}

# The file's owner: @{ Readable; Sid; Name }. Any failure -> Readable = $false.
function Get-EduBoticsDiskOwner {
    param(
        [string]$Path
    )
    if (-not $Path) { return @{ Readable = $false; Sid = ""; Name = "" } }
    try {
        $acl = Get-Acl -LiteralPath $Path -ErrorAction Stop
        $sid = [string]($acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value)
        $name = [string]$acl.Owner
        return @{ Readable = $true; Sid = $sid; Name = $name }
    } catch {
        return @{ Readable = $false; Sid = ""; Name = "" }
    }
}

# The SID of the account this runs as, or "" when it cannot be read.
function Get-EduBoticsCurrentUserSid {
    try {
        return [string]([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
    } catch {
        return ""
    }
}

# Whether this runs elevated. Fails CLOSED: unreadable = elevated, the state in
# which an unregister could delete another account's disk.
function Test-EduBoticsElevated {
    try {
        return [bool]([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch {
        return $true
    }
}

# Pure: whose is the disk? "Own" only on proof (a readable owner equal to this
# account's SID); "Unknown" when the owner or this account cannot be read, or the
# owner is SYSTEM (S-1-5-18) or a built-in group (S-1-5-32-*: an older WSL may
# leave Administratoren as the owner, which proves nothing); else "Other".
function Resolve-DiskOwnership {
    param(
        [string]$CurrentSid,
        [hashtable]$Owner
    )
    if (($null -eq $Owner) -or (-not $Owner.Readable)) { return "Unknown" }
    $sid = [string]$Owner.Sid
    if (-not $CurrentSid) { return "Unknown" }
    if (($sid -eq "S-1-5-18") -or $sid.StartsWith("S-1-5-32-", [System.StringComparison]::OrdinalIgnoreCase)) { return "Unknown" }
    if ($sid -and [string]::Equals($sid, $CurrentSid, [System.StringComparison]::OrdinalIgnoreCase)) { return "Own" }
    return "Other"
}

# Pure: may this caller `wsl --unregister` the registration? A disk proven
# missing deletes nothing; a disk proven this account's is its own to rebuild;
# un-elevated, WSL's DACL keeps another account's disk safe, so an owner that is
# merely UNKNOWN is allowed there — never elevated, and never "Other".
function Resolve-UnregisterPermission {
    param(
        [string]$DiskState,
        [string]$Ownership,
        [bool]$Elevated
    )
    if ($DiskState -eq "Missing") { return "Allow" }
    if (($DiskState -eq "Present") -and ($Ownership -eq "Own")) { return "Allow" }
    if ((-not $Elevated) -and (($Ownership -eq "Own") -or ($Ownership -eq "Unknown"))) { return "Allow" }
    return "Refuse"
}
