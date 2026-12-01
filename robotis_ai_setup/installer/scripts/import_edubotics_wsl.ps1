# import_edubotics_wsl.ps1 — Import the bundled EduBotics WSL2 distro
#
# Reads wsl_rootfs/edubotics-rootfs.tar.gz shipped inside {app}, imports it as a
# WSL2 distro named "EduBotics" for the Windows account that runs this script,
# and waits for dockerd to come up.
#
# WHO RUNS IT. A WSL registration belongs to ONE Windows account (HKCU\...\Lxss),
# so this script acts on whoever runs it: the installer's Step 4 (elevated, the
# account that typed the admin credentials), finalize_install.ps1's default mode
# (elevated; the GUI starts it at first start, so the account that elevates
# gets the environment) and IT by hand. The GUI's own un-elevated import for the
# logged-in account is parked for a later release. As SYSTEM (an Intune install)
# it imports nothing; the GUI's first start sets the environment up instead.
#
# Safe to re-run. When the existing distro's baked rootfs version
# (/etc/edubotics-rootfs-version) matches the shipped wsl_rootfs/ROOTFS_VERSION,
# the import is SKIPPED and the distro — including its Docker volumes
# (datasets, HF cache, calibration) — is preserved. Only a proven rootfs change
# with consent (-AllowDestructiveReimport, or -Force) rebuilds it.
#
# EXIT CODES (finalize_install.ps1 mirrors them; gui_app.py knows finalize's
# 0, 10, 11 and 12 and reports any other code as a failure):
#    0  done (imported, or skipped because the distro is current; as SYSTEM:
#       nothing to do)
#    1  failed (the console carries the cause)
#   11  WSL2 cannot start (a hypervisor-class import failure, or an existing
#       distro whose VM did not start for the stamp probe)
#   12  a rootfs rebuild is needed and nobody consented
#   13  a disk file this script cannot prove free is in the way: at the import
#       target, or a rebuild whose registered disk is not provably this
#       account's. Nothing was imported, unregistered or deleted.
#   14  this account's registration points at a disk file that is proven
#       missing; -ReplaceMissingDisk re-sets it up (nothing is deleted)
#
# REPORT LINES. Besides its German console output it prints machine-readable
# lines `EDUBOTICS_REPORT_<KEY>=<value>` (later lines win): REMEDY_KIND and
# WSL_CODE on every exit 11; DISK_ROLE (target | registered) and DISK_PATH on
# every exit 13 and 14; DISK_OWNER_KIND (own | other | unknown) and DISK_OWNER on
# every exit 13, for a caller that reads them (the GUI's own import, a later
# release). The same words are left in $global:EDUBOTICS_REMEDY_PROBLEM_DE / _NEXTSTEP_DE for finalize.
#
# DISK SAFETY (Phase 0, release 2.41.5; spec A D-A1…D-A4):
#   * This script never deletes a disk. Until 2.41.5 a failed `wsl --import`
#     deleted <InstallRoot>\ext4.vhdx; WSL deletes every disk it
#     created itself, so that line only ever deleted a disk WSL had refused
#     because it was ALREADY there — another account's datasets in the shared
#     ProgramData folder.
#   * A disk file at the import target is never imported over: exit 13, named
#     as this account's leftover, another account's (by name) or unknown.
#   * The default target is per account, %LOCALAPPDATA%\EduBotics\wsl — a
#     profile folder only its owner, SYSTEM and Administrators can write, so two
#     accounts never meet at one path. An explicit -InstallRoot keeps working
#     under the same refusal.
#   * Every unregister of the distro goes through Invoke-GuardedUnregister. WSL deletes
#     the registration's disk under the CALLER's token, so an elevated
#     unregister of a registration that points at another account's disk would
#     delete it: allowed only for a disk proven missing, proven this account's,
#     or — un-elevated only — of unknown owner.

param(
    [string]$DistroName   = "EduBotics",
    # "" = this account's own folder, %LOCALAPPDATA%\EduBotics\wsl (resolved
    # below). Before 2.41.5 the default was the shared ProgramData folder.
    [string]$InstallRoot  = "",
    [string]$RootfsPath   = "",  # resolved below if empty
    # Restore the pre-2026-06 unconditional unregister+re-import (manual
    # recovery from a corrupted distro; DESTROYS the Docker volumes). Goes
    # through the same unregister gate as every rebuild.
    [switch]$Force,
    # Permit a version-mismatch re-import (which DESTROYS the Docker volumes).
    # The .iss Step 4 passes this because ShouldImportDistro already obtained the
    # student's consent via a MsgBox, and the GUI after its own consent dialog;
    # finalize_install.ps1 forwards it only when its caller passed it.
    [switch]$AllowDestructiveReimport,
    # Bypass the .reboot_required deferral guard below. finalize_install.ps1
    # passes this AFTER virtualization_ready.ps1's verdict came back Ready or
    # Unknown (never RebootRequired / VirtualizationDisabled) — so the flag,
    # which finalize clears only after a FULL success, must not defer the import
    # here. The installer's Step 4 does NOT pass it (its ShouldImportDistro
    # Check already gates on IsRebootRequired).
    [switch]$PostReboot,
    # Consent to re-set up a registration whose disk file is PROVEN missing
    # (exit 14 without it). Unregistering such a registration deletes nothing.
    # Never unregisters a disk that is present or whose state is unknown.
    [switch]$ReplaceMissingDisk
)

# German words for the disk situations, each declared ONCE. One-line
# double-quoted strings without double quotes, dollar signs, backticks or
# typographic quotes (PowerShell reads „ “ ” as quote characters); placeholders
# {ordner}, {datei}, {konto} are filled with .Replace() (literal, never a regex).
# (The GUI's byte-equal twins come with its own import, a later release.)
$DISK_OTHER_PROBLEM_DE = "Im Ordner {ordner} liegt bereits eine EduBotics-Festplattendatei (ext4.vhdx) des Windows-Kontos ({konto}). EduBotics verwendet sie nicht, überschreibt sie nicht und löscht sie nicht."
$DISK_OWN_PROBLEM_DE = "Im Ordner {ordner} liegt eine EduBotics-Festplattendatei (ext4.vhdx) dieses Windows-Kontos, die zu keiner eingerichteten EduBotics-Umgebung gehört — vermutlich der Rest eines abgebrochenen Einrichtungsversuchs. Sie kann Daten enthalten; EduBotics überschreibt sie nicht und löscht sie nicht."
$DISK_UNKNOWN_PROBLEM_DE = "Im Ordner {ordner} liegt bereits eine EduBotics-Festplattendatei (ext4.vhdx), die zu keiner eingerichteten EduBotics-Umgebung dieses Windows-Kontos gehört. Wem sie gehört, lässt sich nicht feststellen; EduBotics überschreibt sie nicht und löscht sie nicht."
$DISK_IN_THE_WAY_NEXTSTEP_DE = "Bitte die IT-Betreuung informieren und ihr das Protokoll zeigen. Die Datei bitte nur dann umbenennen oder entfernen, wenn sicher ist, dass niemand ihre Daten mehr braucht; danach EduBotics erneut öffnen."
$REBUILD_NOT_OURS_PROBLEM_DE = "Die EduBotics-Umgebung dieses Windows-Kontos verweist auf die Festplattendatei {datei}, die nicht nachweislich zu diesem Konto gehört. Sie wird deshalb weder neu aufgebaut noch gelöscht."
$REBUILD_NOT_OURS_NEXTSTEP_DE = "Bitte die IT-Betreuung informieren und ihr das Protokoll zeigen."
$DISK_MISSING_PROBLEM_DE = "Die Festplattendatei der EduBotics-Umgebung dieses Windows-Kontos fehlt: {datei}. Was darin gespeichert war (Datensätze, die nicht zu Hugging Face hochgeladen wurden, heruntergeladene Modelle, die Roboter-Studio-Kalibrierung), ist dort nicht mehr vorhanden."
$DISK_MISSING_NEXTSTEP_DE = "EduBotics kann die Umgebung für dieses Windows-Konto neu einrichten. Dabei wird nur der Eintrag der fehlenden Umgebung entfernt; es wird keine Datei gelöscht."
$SYSTEM_ACCOUNT_SKIP_DE = "Die EduBotics-Umgebung wird nicht für das Systemkonto eingerichtet, sondern beim ersten Start von EduBotics für das angemeldete Windows-Konto."
$NO_LOCALAPPDATA_DE = "Der Ordner für lokale Programmdaten dieses Windows-Kontos (LOCALAPPDATA) ist nicht bekannt — die EduBotics-Umgebung kann nicht eingerichtet werden."
# Filled into {datei} when not even the registry names a path.
$UNKNOWN_PATH_DE = "(unbekannt)"

# EAP=Continue, NOT Stop (load-bearing — mirrors verify_system.ps1). In Windows
# PowerShell 5.1 a native command (wsl/docker) writing to stderr is promoted to a
# TERMINATING NativeCommandError under EAP=Stop — for every redirection form, and
# even on success (`docker info` prints a swap-limit warning to stderr on a healthy
# daemon). Under Stop this aborted the dockerd-readiness poll on iteration 1, so the
# import "failed" and the offline image load was silently skipped. Native outcomes
# are checked via $LASTEXITCODE; do NOT revert to Stop without wrapping every
# wsl/docker call in try/catch.
$ErrorActionPreference = "Continue"

function Write-Step { param([string]$msg) Write-Host "`n>> $msg" -ForegroundColor Cyan }
function Write-OK   { param([string]$msg) Write-Host "   OK: $msg" -ForegroundColor Green }
function Write-Warn { param([string]$msg) Write-Host "   WARN: $msg" -ForegroundColor Yellow }
function Write-FAIL { param([string]$msg) Write-Host "   FAIL: $msg" -ForegroundColor Red }

# One machine-readable report line (see the header). The value is made one line
# with no leading or trailing blanks; a later line with the same key wins.
function Write-Report {
    param([string]$Key, [string]$Value)
    $v = ([string]$Value -replace "[\r\n]+", " ").Trim()
    Write-Host ("EDUBOTICS_REPORT_{0}={1}" -f $Key, $v)
}

# The disk words of one refusal: the German problem and next step, printed and
# handed to finalize_install.ps1 through the two globals (same runspace — it
# invokes this script with `&`), exactly like $global:EDUBOTICS_WSL_FAILURE_CODE.
function Set-DiskRemedy {
    param([string]$Problem, [string]$NextStep)
    Write-FAIL $Problem
    Write-Host "   $NextStep" -ForegroundColor Yellow
    $global:EDUBOTICS_REMEDY_PROBLEM_DE = $Problem
    $global:EDUBOTICS_REMEDY_NEXTSTEP_DE = $NextStep
}

# A disk file sits at the import target (exit 13). Its owner picks the words;
# an owner that cannot be read, or another account without a readable name,
# gets the „unknown" wording — the refusal itself needs no proof.
function Write-DiskInTheWay {
    param([string]$Path, [string]$Folder, [switch]$OwnerUnknown)
    $kind = "Unknown"
    $ownerName = ""
    if ((-not $OwnerUnknown) -and $distroHelperOk) {
        try {
            $owner = Get-EduBoticsDiskOwner -Path $Path
            $kind = Resolve-DiskOwnership -CurrentSid (Get-EduBoticsCurrentUserSid) -Owner $owner
            $ownerName = [string]$owner.Name
        } catch {
            $kind = "Unknown"
            $ownerName = ""
        }
    }
    if ($kind -eq "Own") {
        $problem = $DISK_OWN_PROBLEM_DE
    } elseif (($kind -eq "Other") -and $ownerName) {
        $problem = $DISK_OTHER_PROBLEM_DE.Replace("{konto}", $ownerName)
    } else {
        $problem = $DISK_UNKNOWN_PROBLEM_DE
    }
    $problem = $problem.Replace("{ordner}", $Folder)
    Set-DiskRemedy $problem $DISK_IN_THE_WAY_NEXTSTEP_DE
    Write-Report "DISK_ROLE" "target"
    Write-Report "DISK_PATH" $Path
    Write-Report "DISK_OWNER_KIND" $kind.ToLowerInvariant()
    Write-Report "DISK_OWNER" $ownerName
}

# "Present" | "Absent" | "Unknown" for the import target — inline, not through
# the helper file (a partially-copied {app}\scripts must not lose the check).
# Only "the item was not found" is free; anything else refuses.
function Get-TargetState {
    param([string]$Path)
    try {
        $null = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        return "Present"
    } catch [System.Management.Automation.ItemNotFoundException] {
        return "Absent"
    } catch {
        return "Unknown"
    }
}

# THE ONE unregister call of the EduBotics distro in this script (D-A4).
# Returns "Done", "Failed" or "Refused". WSL deletes the registration's disk
# under the caller's token, so the disk is re-read here, right before the call,
# and Resolve-UnregisterPermission decides; -Reason "missing" additionally
# requires the disk to be proven missing at this moment.
function Invoke-GuardedUnregister {
    param([string]$Reason)
    $disk = @{ Path = ""; State = "Unknown"; BasePath = "" }
    $ownership = "Unknown"
    $owner = @{ Readable = $false; Sid = ""; Name = "" }
    $permission = "Refuse"
    if ($distroHelperOk) {
        try {
            $disk = Get-EduBoticsDistroDisk -DistroName $DistroName
            if ($disk.State -ne "Missing") { $owner = Get-EduBoticsDiskOwner -Path $disk.Path }
            $ownership = Resolve-DiskOwnership -CurrentSid (Get-EduBoticsCurrentUserSid) -Owner $owner
            $elevated = Test-EduBoticsElevated
            $permission = Resolve-UnregisterPermission -DiskState $disk.State -Ownership $ownership -Elevated $elevated
            Write-Host "   Festplattendatei der Umgebung: $($disk.Path) (Zustand: $($disk.State), Besitz: $ownership, Administrator: $elevated)"
        } catch {
            $permission = "Refuse"
        }
    }
    if (($Reason -eq "missing") -and ($disk.State -ne "Missing")) { $permission = "Refuse" }
    if ($permission -ne "Allow") {
        $datei = [string]$disk.Path
        if (-not $datei) { $datei = [string]$disk.BasePath }
        if (-not $datei) { $datei = $UNKNOWN_PATH_DE }
        Set-DiskRemedy $REBUILD_NOT_OURS_PROBLEM_DE.Replace("{datei}", $datei) $REBUILD_NOT_OURS_NEXTSTEP_DE
        Write-Report "DISK_ROLE" "registered"
        Write-Report "DISK_PATH" ([string]$disk.Path)
        Write-Report "DISK_OWNER_KIND" $ownership.ToLowerInvariant()
        Write-Report "DISK_OWNER" ([string]$owner.Name)
        return "Refused"
    }
    Write-Host "   Unregistering existing $DistroName ($Reason)..." -ForegroundColor White
    wsl --unregister $DistroName *>$null
    if ($LASTEXITCODE -ne 0) { return "Failed" }
    return "Done"
}

# Shared `wsl` failure classifier (Get-WslFailureClass). Dot-sourced SOFTLY:
# unlike finalize_install.ps1, this script is also the installer's [Run] Step 4,
# where hard-failing a fresh install over a missing DIAGNOSTIC file would be the
# worse trade. Absent helper => $failClass stays "" => byte-identical wording to
# before this change. Test-Path first either way (Controlled Folder Access can
# leave a partially-copied {app}\scripts).
$virtHelper = Join-Path $PSScriptRoot 'virtualization_ready.ps1'
$virtHelperOk = $false
if (Test-Path $virtHelper) {
    . $virtHelper
    $virtHelperOk = $true
}

# Three-way registration (wsl_distro_state.ps1). Soft for the same reason: an
# absent helper falls back to the old two-way read below, byte-identical to
# before, so a partially-copied {app}\scripts never hard-fails the installer.
$distroHelper = Join-Path $PSScriptRoot 'wsl_distro_state.ps1'
$distroHelperOk = $false
if (Test-Path $distroHelper) {
    . $distroHelper
    $distroHelperOk = $true
}

# The "WSL2 could not start" report, spelled ONCE for both places this script
# meets it: an existing distro that did not start for the stamp probe, and a
# `wsl --import` whose failure classified as "hypervisor". It does three things
# and asserts nothing it cannot know:
#   * hands the classified CODE and CLASS back to finalize_install.ps1 through
#     $global:EDUBOTICS_WSL_FAILURE_CODE / $global:EDUBOTICS_WSL_FAILURE_CLASS
#     (same runspace — finalize invokes this script with `&`), so finalize can
#     pick the remedy for the GUI;
#   * prints the CIM facts the remedy kind is chosen from, when the helper is
#     there to read them (this script also runs standalone as the installer's
#     [Run] Step 4, where there is no finalize transcript to carry them);
#   * prints a short German pointer that never claims a single cause — the
#     old text named „genau zwei Ursachen" and was wrong on a PC whose
#     hypervisor was running.
function Write-HypervisorRemedy {
    param([string]$Text)
    $code = ""
    $class = ""
    if ($virtHelperOk) {
        $code = Get-WslFailureCode -Text $Text
        $class = Get-WslFailureClass -Text $Text
    }
    $global:EDUBOTICS_WSL_FAILURE_CODE = $code
    $global:EDUBOTICS_WSL_FAILURE_CLASS = $class
    $kind = "Unclassified"
    if ($virtHelperOk) {
        try {
            $st = Get-RebootState -FlagPath $rebootFlag
            # Under -PostReboot finalize printed these same facts moments ago.
            if (-not $PostReboot) { foreach ($note in @($st.Notes)) { Write-Host "   $note" } }
            $kind = Get-HypervisorRemedyKind -State $st -FailureCode $code -FailureClass $class
        } catch {
            Write-Host "   (Virtualisierungsstatus nicht lesbar: $_)" -ForegroundColor Yellow
        }
    }
    # Every exit 11 names its remedy kind and wsl's code for the GUI, which runs
    # this script on its own and has no finalize transcript to read them from.
    Write-Report "REMEDY_KIND" $kind
    Write-Report "WSL_CODE" $code
    $codeLabel = if ($code) { $code } else { "unbekannt" }
    Write-Host "   WSL2 konnte nicht starten (Fehlerart: $kind, Fehlercode: $codeLabel)." -ForegroundColor Red
    # Under -PostReboot, finalize_install.ps1 prints the full remedy for this
    # kind on the very next lines (Fail-WithHypervisorRemedy); a second, shorter
    # copy here would only make the transcript say it twice.
    if ($PostReboot) { return }
    if ($kind -eq "Firmware") {
        Write-Host "   Laut Windows ist die Virtualisierung (VT-x/AMD-V) im BIOS/UEFI ausgeschaltet." -ForegroundColor Red
        Write-Host "   Bitte die IT-Betreuung der Schule bitten, sie im BIOS/UEFI einzuschalten." -ForegroundColor Red
    } elseif ($kind -eq "Disk") {
        Write-Host "   Bitte den PC neu starten (Neu starten, nicht Herunterfahren). Hilft das nicht," -ForegroundColor Red
        Write-Host "   bitte die IT-Betreuung informieren (Datei ext4.vhdx vorhanden und nicht von" -ForegroundColor Red
        Write-Host "   Virenschutz/Backup gesperrt, Ordner nicht komprimiert, Speicherplatz, wsl --update)." -ForegroundColor Red
    } elseif ($kind -eq "Unclassified") {
        Write-Host "   Bitte den PC neu starten (Neu starten, nicht Herunterfahren). Hilft das nicht," -ForegroundColor Red
        Write-Host "   bitte die IT-Betreuung informieren und ihr dieses Protokoll zeigen." -ForegroundColor Red
    } else {
        Write-Host "   Bitte den PC neu starten (Neu starten, nicht Herunterfahren). Hilft das nicht," -ForegroundColor Red
        Write-Host "   bitte die IT-Betreuung informieren (Dienst vmcompute, hypervisorlaunchtype," -ForegroundColor Red
        Write-Host "   Windows-Funktion VM-Plattform, Virtualisierung im BIOS/UEFI)." -ForegroundColor Red
    }
}

# ── The existing distro's rootfs stamp, with PROOF that its VM started ──────
# ONE command runs INSIDE the distro: it prints a sentinel first, then the stamp
# or a second sentinel when the stamp file does not exist. Only the first
# sentinel proves the VM started; only the second proves the stamp is genuinely
# ABSENT — the one state (a distro from an installer <= 2.6.0) that earns the
# destructive one-final re-import.
#
# The old read was `wsl -d EduBotics -- cat /etc/edubotics-rootfs-version`, and
# ANY failure of it counted as "no stamp". That conflated two states: a distro
# with no stamp, and a distro whose VM cannot start at all. Classifying the
# failure (the four HCS tokens) only narrowed it — a VM that fails with any
# other code (MountVhd/HCS/0x80070032, HCS_E_CONNECTION_TIMEOUT,
# CreateVm/HCS/0x80070422) still got exit 12 and, after the installer's consent
# box, an unregister of an intact distro. Now the rule is proof-only: no
# first sentinel, no rebuild — whatever wsl said, and whether or not it could
# be classified.
#
# `--exec /bin/sh -c`: without --exec wsl joins the arguments back into ONE
# command line for the default shell and the script loses its quoting. The
# script has no `$`, no pipe and no redirection, so neither PowerShell 5.1's
# native-argument quoting nor cmd.exe (the installer runs the same script) can
# change it. robotis_ai_setup.iss::ProbeDistroStamp sends the SAME script with
# the SAME sentinels; a test pins the spellings equal.
$STAMP_PROBE_VM_UP  = 'EDUBOTICS_VM_UP'
$STAMP_PROBE_ABSENT = 'EDUBOTICS_STAMP_ABSENT'
$STAMP_PROBE_SCRIPT = 'echo EDUBOTICS_VM_UP; if [ -e /etc/edubotics-rootfs-version ]; then cat /etc/edubotics-rootfs-version; else echo EDUBOTICS_STAMP_ABSENT; fi'

# @{ State = "Present" | "Absent" | "NoProof"; Version; Output }.
function Get-ExistingDistroStamp {
    param([string]$Name)
    $out = ""
    try {
        $out = ((& wsl -d $Name --exec /bin/sh -c $STAMP_PROBE_SCRIPT 2>&1 | Out-String -Width 4096) -replace "`0", "")
    } catch {
        $out = "$_"
    }
    # The same walk as the .iss: nothing counts before the VM sentinel; after
    # it, the absent sentinel or the first non-empty line (the stamp) decides.
    # A VM that started with an EMPTY stamp file is "Present" with version "",
    # which is honestly a different version.
    $state = "NoProof"
    $version = ""
    foreach ($raw in ($out -split "`r?`n")) {
        $l = ([string]$raw).Trim()
        if ($l -eq $STAMP_PROBE_VM_UP) {
            $state = "Present"
        } elseif (($state -eq "Present") -and ($l -eq $STAMP_PROBE_ABSENT)) {
            return @{ State = "Absent"; Version = ""; Output = $out }
        } elseif (($state -eq "Present") -and $l -and (-not $version)) {
            $version = $l
        }
    }
    return @{ State = $state; Version = $version; Output = $out }
}

# As SYSTEM (an Intune / SCCM install), import nothing: the environment would
# land in the system profile, where no student ever sees it. The GUI's first
# start sets it up through the elevated finalize, for the account that elevates
# (spec A D-A9). FIRST, before any wsl call.
$runsAsSystem = $false
try { $runsAsSystem = [bool]([Security.Principal.WindowsIdentity]::GetCurrent().IsSystem) } catch { $runsAsSystem = $false }
if ($runsAsSystem) {
    Write-Host "   $SYSTEM_ACCOUNT_SKIP_DE"
    exit 0
}

# Bail if prerequisites phase still needs a reboot (WSL2 not fully up yet).
#
# -PostReboot bypasses this guard. finalize_install.ps1 keeps .reboot_required
# set until its FULL success (import + pull), so that a mid-way failure still
# leaves the GUI the "reboot pending" routing signal it reads BEFORE our exit
# code. That means the flag is still on disk when finalize calls us on the
# legitimate post-reboot path — without the switch we would defer forever and
# finalize would report success over an import that never ran.
$rebootFlag = Join-Path $PSScriptRoot ".reboot_required"
if ((Test-Path $rebootFlag) -and (-not $PostReboot)) {
    Write-Warn "Reboot pending from WSL2 install — deferring EduBotics import until next launch."
    exit 0
}

# The disk folder: this account's own unless the caller named one (D-A3). A
# profile folder is ACLed to its owner, SYSTEM and Administrators, while under
# %ProgramData% any standard user can create — and own — a folder.
if (-not $InstallRoot) {
    if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
        Write-FAIL $NO_LOCALAPPDATA_DE
        exit 1
    }
    $InstallRoot = Join-Path $env:LOCALAPPDATA 'EduBotics\wsl'
}
Write-Host "   Zielordner: $InstallRoot"

# Resolve rootfs path. Production: {app}\wsl_rootfs\edubotics-rootfs.tar.gz
# (shipped by the Inno Setup [Files] section). Dev tree: both the build script's
# output directory (installer\assets\) and the production-style sibling work.
if (-not $RootfsPath) {
    $appRoot = Split-Path -Parent $PSScriptRoot
    $candidates = @(
        (Join-Path $appRoot "wsl_rootfs\edubotics-rootfs.tar.gz"),  # production
        (Join-Path $appRoot "assets\edubotics-rootfs.tar.gz"),       # dev (next to this script)
        (Join-Path (Split-Path -Parent $appRoot) "installer\assets\edubotics-rootfs.tar.gz")  # dev (one-up)
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { $RootfsPath = $c; break }
    }
    if (-not $RootfsPath) { $RootfsPath = $candidates[0] }  # for the error message below
}

Write-Step "Checking rootfs archive..."
if (-not (Test-Path $RootfsPath)) {
    Write-FAIL "Rootfs nicht gefunden: $RootfsPath"
    Write-Host "   Der Installer ist unvollständig. Bitte neu herunterladen." -ForegroundColor Red
    exit 1
}
$sizeMB = [math]::Round((Get-Item $RootfsPath).Length / 1MB, 1)
Write-OK "Rootfs: $RootfsPath ($sizeMB MB)"

# Rootfs upgrade gate (2026-06-05). The unconditional unregister+re-import on
# every upgrade silently DESTROYED the distro's Docker volumes (recorded
# datasets, HF cache, Roboter-Studio calibration). build_rootfs.sh now bakes
# wsl_rootfs/ROOTFS_VERSION into /etc/edubotics-rootfs-version; when the
# existing distro carries the SAME stamp as this installer's shipped rootfs,
# the import is skipped and the student's data survives the upgrade. The
# installer UI additionally asks for consent before a destructive re-import
# (robotis_ai_setup.iss::ShouldImportDistro); this script re-checks the gate
# so manual invocations behave identically. Distros imported by installers
# <= 2.6.0 have no marker -> gate misses -> one final re-import.
$shippedVersion = ""
foreach ($vf in @(
    (Join-Path (Split-Path -Parent $RootfsPath) "ROOTFS_VERSION"),  # production: next to the tarball
    (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) "wsl_rootfs\ROOTFS_VERSION")  # dev tree
)) {
    if (Test-Path $vf) {
        try { $shippedVersion = (Get-Content $vf -First 1).Trim() } catch { $shippedVersion = "" }
        if ($shippedVersion) { break }
    }
}

# Detect an existing EduBotics distro (upgrade path)
Write-Step "Checking for existing EduBotics distro..."
$existing = $false
if ($distroHelperOk) {
    $registration = Get-EduBoticsDistroRegistration -DistroName $DistroName
    if ($registration -eq "Unresponsive") {
        # WSL did not answer, so whether the distro exists is UNKNOWN. Both
        # things this script could do next are wrong for that: an import over
        # a registration that may exist, or the upgrade path's unregister of a
        # distro whose data we cannot even see. Refuse before either.
        Write-FAIL "WSL antwortet gerade nicht — die EduBotics-Umgebung wird NICHT eingerichtet oder verändert."
        Write-Host "   Bitte den PC neu starten (Neu starten, nicht Herunterfahren) und die Einrichtung erneut starten." -ForegroundColor Red
        Write-Host "   Eine vorhandene Umgebung und ihre Daten bleiben unberührt." -ForegroundColor Yellow
        exit 1
    }
    $existing = ($registration -eq "Registered")
} else {
    try {
        $listed = wsl --list --quiet 2>&1
        foreach ($line in $listed) {
            if (($line -replace "`0", "").Trim() -eq $DistroName) {
                $existing = $true
                break
            }
        }
    } catch { }
}

# A registration whose disk file is PROVEN missing (D-A5) — the 2026-11-20 field
# state. Its stamp cannot be read (the VM cannot start without its disk), so the
# stamp probe is not run: name the file, and re-set it up only with consent.
# Unregistering it deletes nothing (WSL skips a missing disk); Invoke-
# GuardedUnregister re-reads the disk right before the call and refuses unless
# it is still missing.
if ($existing -and $distroHelperOk) {
    $registeredDisk = @{ Path = ""; State = "Unknown"; BasePath = "" }
    try { $registeredDisk = Get-EduBoticsDistroDisk -DistroName $DistroName } catch { }
    if ($registeredDisk.State -eq "Missing") {
        Set-DiskRemedy $DISK_MISSING_PROBLEM_DE.Replace("{datei}", [string]$registeredDisk.Path) $DISK_MISSING_NEXTSTEP_DE
        Write-Report "DISK_ROLE" "registered"
        Write-Report "DISK_PATH" ([string]$registeredDisk.Path)
        if (-not $ReplaceMissingDisk) {
            exit 14
        }
        $unregistered = Invoke-GuardedUnregister -Reason "missing"
        if ($unregistered -eq "Refused") {
            exit 13
        }
        if ($unregistered -ne "Done") {
            Write-FAIL "Konnte existierenden Distro nicht entfernen."
            exit 1
        }
        Write-OK "Eintrag der fehlenden Umgebung entfernt — sie wird neu eingerichtet."
        $existing = $false
    }
}

$skipImport = $false
if ($existing) {
    $distroVersion = ""
    # "Present" / "Absent" / "NoProof", or "" when the stamp is not read at all
    # (-Force, or a dev build that ships no ROOTFS_VERSION — both unchanged).
    $stampState = ""
    if (-not $Force -and $shippedVersion) {
        $stamp = Get-ExistingDistroStamp -Name $DistroName
        $stampState = $stamp.State
        $distroVersion = $stamp.Version
        if ($stampState -eq "NoProof") {
            # The distro did not start for the probe. Whatever wsl said —
            # classified or not — that proves NOTHING about the stamp, so no
            # rebuild is offered or run, whatever consent was given: the
            # unregister below would destroy every dataset, the HF cache and the
            # calibration of a distro that may be perfectly intact. Report why it
            # did not start instead.
            if (-not [string]::IsNullOrWhiteSpace($stamp.Output)) { Write-Host $stamp.Output.TrimEnd() }
            Write-FAIL "Die vorhandene EduBotics-Umgebung ließ sich nicht starten — sie wird NICHT neu aufgebaut."
            Write-HypervisorRemedy -Text $stamp.Output
            Write-Host "   Die Umgebung und ihre Daten bleiben erhalten." -ForegroundColor Yellow
            # 11 like the import's own hypervisor refusal below: finalize maps it
            # to $EXIT_VIRT; Inno's [Run] Step 4 ignores exit codes.
            exit 11
        }
    }
    if ($distroVersion -and ($distroVersion -eq $shippedVersion)) {
        Write-OK "Vorhandene EduBotics-Umgebung ist aktuell (Rootfs-Version $shippedVersion) — Import übersprungen."
        Write-Host "   Lokale Daten (Datensätze, Modelle, Kalibrierung) bleiben erhalten." -ForegroundColor Green
        $skipImport = $true
    } else {
        # Destructive re-import (unregister + re-import) WIPES the distro's
        # Docker volumes (datasets, HF cache, calibration). Require explicit
        # consent — -Force (manual recovery) OR -AllowDestructiveReimport (the
        # .iss Step 4, gated behind the ShouldImportDistro consent MsgBox).
        # Without either, REFUSE rather than silently wipe: this closes the gap
        # where finalize_install.ps1 (which passes NEITHER) would have wiped a
        # student's data on a rootfs bump during a reboot-pending upgrade.
        if (-not ($Force -or $AllowDestructiveReimport)) {
            Write-FAIL "Rootfs-Update erfordert eine Neuinstallation über den Installer."
            if ($stampState -eq "Absent") {
                Write-Host "   Die vorhandene Umgebung hat keinen Rootfs-Versionsstempel (mit einem älteren Installer eingerichtet); neue Version '$shippedVersion'." -ForegroundColor Yellow
            } elseif ($stampState -eq "Present") {
                Write-Host "   Vorhandene Rootfs-Version '$distroVersion' passt nicht zur neuen Version '$shippedVersion'." -ForegroundColor Yellow
            }
            Write-Host "   Ein automatischer Neuaufbau würde lokale Daten löschen und wird ohne" -ForegroundColor Yellow
            Write-Host "   Zustimmung nicht durchgeführt. Bitte den EduBotics-Installer erneut" -ForegroundColor Yellow
            Write-Host "   ausführen — er fragt vor dem Neuaufbau nach Zustimmung." -ForegroundColor Yellow
            # 12, not 1: this refusal has ONE specific remedy, and it is the
            # designed-for outcome rather than a malfunction.
            # finalize_install.ps1 maps it to the German "Installer erneut
            # ausführen" instruction instead of a generic failure. Inno's [Run]
            # Step 4 ignores exit codes, so this code is finalize-only.
            exit 12
        }
        if ($Force) {
            Write-Host "   Re-Import erzwungen (-Force)." -ForegroundColor White
        } elseif ($stampState -eq "Absent") {
            Write-Host "   Vorhandene Umgebung ohne Rootfs-Versionsstempel (neu: '$shippedVersion') — Neuaufbau mit Zustimmung." -ForegroundColor White
        } else {
            Write-Host "   Rootfs-Version unterschiedlich (vorhanden: '$distroVersion', neu: '$shippedVersion') — Neuaufbau mit Zustimmung." -ForegroundColor White
        }
        # Through the ONE guarded unregister (D-A4): WSL deletes the
        # registration's disk with it, under this caller's token.
        $unregistered = Invoke-GuardedUnregister -Reason "rebuild"
        if ($unregistered -eq "Refused") {
            exit 13
        }
        if ($unregistered -ne "Done") {
            Write-FAIL "Konnte existierenden Distro nicht entfernen."
            exit 1
        }
        Write-OK "Existing distro removed"
    }
}

if (-not $skipImport) {
    # Ensure install root exists.
    #
    # A PRE-EXISTING $InstallRoot is not automatically trustworthy. We may run
    # elevated and are about to write ext4.vhdx — every recorded dataset, the HF
    # cache and the Roboter-Studio calibration — into this path. The default is
    # this account's own profile folder (owner, SYSTEM and Administrators only),
    # but an explicit -InstallRoot may name a folder under %ProgramData%, which
    # carries an inherited `BUILTIN\Users:(CI)(AD)` ACE (create-folder) and
    # `CREATOR OWNER:(OI)(CI)(IO)(F)`: a standard user can create a directory
    # there and OWN it before we ever run; if it is a junction/symlink, the write
    # lands wherever they pointed it and this becomes an elevated arbitrary-write.
    # (Until 2026-07-19 the diagnostics ACL made that strictly worse by granting
    # Users:Modify on the PARENT — that grant now sits on the …\EduBotics\logs
    # leaf; see install_prerequisites.ps1.) We only CREATE the directory when it
    # is absent, so we never re-ACL an existing one — refuse the two shapes we can
    # detect instead of importing into them.
    if (Test-Path $InstallRoot) {
        $rootItem = $null
        try {
            $rootItem = Get-Item -LiteralPath $InstallRoot -Force -ErrorAction Stop
        } catch {
            Write-FAIL "Installationsverzeichnis $InstallRoot konnte nicht geprüft werden: $_"
            Write-Host "   Bitte das Verzeichnis entfernen und die Installation erneut starten." -ForegroundColor Red
            exit 1
        }
        if ($rootItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            Write-FAIL "Installationsverzeichnis $InstallRoot ist eine Verknüpfung (Junction) und wird nicht verwendet."
            Write-Host "   Das kann ein Manipulationsversuch sein. Bitte das Verzeichnis entfernen" -ForegroundColor Red
            Write-Host "   und die Installation erneut starten." -ForegroundColor Red
            exit 1
        }
        if (-not ($rootItem.Attributes -band [System.IO.FileAttributes]::Directory)) {
            Write-FAIL "Installationspfad $InstallRoot ist kein Verzeichnis."
            Write-Host "   Bitte die Datei entfernen und die Installation erneut starten." -ForegroundColor Red
            exit 1
        }
    } else {
        New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
    }

    # A disk file already at the target is never imported over (D-A2): this
    # account has no registration that uses it (the registered branch above
    # either kept the distro or unregistered it, and WSL deletes the disk of an
    # unregistered distro), so it is a leftover of this account, another
    # account's disk, or unknown. All three refuse; the owner only picks the
    # words. Nothing is deleted.
    $target = Join-Path $InstallRoot 'ext4.vhdx'
    $targetState = Get-TargetState -Path $target
    if ($targetState -ne "Absent") {
        if ($targetState -eq "Present") {
            Write-DiskInTheWay -Path $target -Folder $InstallRoot
        } else {
            Write-DiskInTheWay -Path $target -Folder $InstallRoot -OwnerUnknown
        }
        exit 13
    }

    Write-Step "Importing $DistroName (can take 1-3 minutes)..."

    # Disk-space preflight. `wsl --import` is not atomic: if it runs out of
    # space mid-copy, it leaves a corrupt VHDX and a subsequent re-run tries
    # to import over broken state. 20 GB gives dockerd + the 3 images + some
    # working room.
    try {
        $drive = ([System.IO.DirectoryInfo]$InstallRoot).Root.FullName.TrimEnd('\').TrimEnd(':')
        $vol = Get-Volume -DriveLetter $drive -ErrorAction Stop
        $freeGb = [math]::Round($vol.SizeRemaining / 1GB, 1)
        if ($freeGb -lt 20) {
            Write-FAIL "Nicht genug Speicher auf Laufwerk $drive`: ${freeGb} GB frei, 20 GB werden benötigt."
            Write-Host "   Bitte Speicher freigeben und Installation erneut starten." -ForegroundColor Red
            exit 1
        }
    } catch {
        Write-Host "   (Speicherplatz-Prüfung übersprungen: $_)" -ForegroundColor Yellow
    }

    # SHA256 integrity check on the rootfs tar. If a matching .sha256 file
    # ships alongside, verify it before wasting 1-3 minutes on `wsl --import`
    # of a corrupted/swapped tarball.
    #
    # Audit H22: the sidecar verify used to be fail-SOFT — a yellow warning
    # on read error and the import proceeded. That defeats the entire
    # point of shipping a sidecar (tamper detection). The sidecar IS
    # shipped by build_rootfs.sh, so its absence is suspicious, not a
    # routine state. Hard-fail on read or parse error.
    $sha256File = "$RootfsPath.sha256"
    if (Test-Path $sha256File) {
        $expectedLine = $null
        try {
            $expectedLine = (Get-Content $sha256File -First 1).Trim()
        } catch {
            Write-FAIL "SHA256-Sidecar konnte nicht gelesen werden: $_"
            Write-Host "   Die Datei $sha256File ist beschädigt oder gesperrt." -ForegroundColor Red
            exit 1
        }
        if (-not $expectedLine) {
            Write-FAIL "SHA256-Sidecar ist leer: $sha256File"
            exit 1
        }
        $expected = ($expectedLine -split '\s+')[0].ToUpper()
        if (-not $expected -or $expected.Length -ne 64) {
            Write-FAIL "SHA256-Sidecar enthält keinen gültigen 64-stelligen Hash."
            exit 1
        }
        $actual = (Get-FileHash -Path $RootfsPath -Algorithm SHA256).Hash.ToUpper()
        if ($expected -ne $actual) {
            Write-FAIL "Rootfs SHA256 passt nicht: expected=$expected actual=$actual"
            Write-Host "   Die Installer-Datei könnte beschädigt oder manipuliert sein." -ForegroundColor Red
            exit 1
        }
        Write-OK "Rootfs SHA256 verified"
    } else {
        # No sidecar at all — log a warning but allow (older installers
        # may legitimately ship without one). build_rootfs.sh always
        # generates the sidecar, so a missing one in a fresh build is
        # the suspicious case; an old release shipped to upgrade is fine.
        Write-Host "   (kein SHA256-Sidecar gefunden: $sha256File)" -ForegroundColor Yellow
    }

    # CAPTURE the import's own words, then echo them VERBATIM so the transcript
    # keeps exactly the evidence it had before, and classify what they say.
    # Until 2026-09-11 this was a bare call whose output nobody read, and the
    # failure branch printed ONE hardcoded triad for every cause — so a dead
    # hypervisor was reported as a disk/antivirus problem, in a transcript where
    # the 20 GB disk precheck and the rootfs SHA-256 had both just PASSED.
    #
    # `2>&1` + NUL-strip is this file's existing house pattern for wsl.exe (see
    # the `wsl --list --quiet` reads above): its output can be BOM-less UTF-16LE.
    # EAP is Continue in this file (see the note at the top), so merging stderr
    # cannot become a terminating NativeCommandError. -Width 4096 matters: the
    # default wraps at the host width and the code token we classify on sits at
    # column 79 of its line.
    $importOut = ((& wsl --import $DistroName $InstallRoot $RootfsPath --version 2 2>&1 | Out-String -Width 4096) -replace "`0", "")
    $importExit = $LASTEXITCODE
    if (-not [string]::IsNullOrWhiteSpace($importOut)) { Write-Host $importOut.TrimEnd() }
    if ($importExit -ne 0) {
        # Classify on the ERROR CODE, never the message: the field transcript
        # carried a German sentence beside an ASCII code token, which is the same
        # reason install_prerequisites.ps1 deleted its English-only
        # `systeminfo | Select-String "Hyper-V Requirements"` probe.
        # "disk" keeps the disk triad below and exit 1: on a FRESH import there
        # is no data to protect, and a disk that cannot be attached or is full
        # is exactly what that triad names.
        $failClass = ""
        $failCode = ""
        if ($virtHelperOk) {
            $failClass = Get-WslFailureClass -Text $importOut
            $failCode = Get-WslFailureCode -Text $importOut
        } elseif ($importOut -match 'ERROR_FILE_EXISTS') {
            $failCode = "ERROR_FILE_EXISTS"
        }
        Write-FAIL "wsl --import fehlgeschlagen (exit $importExit)"
        # NOTHING IS DELETED HERE. Until 2.41.5 this branch removed
        # <InstallRoot>\ext4.vhdx to clean up a „partial" disk. WSL deletes a
        # disk it created during a failed import itself (it marks the disk for
        # deletion only after creating it), so that line only ever deleted a
        # disk WSL had refused because it was ALREADY there — another account's.
        if ($failCode -eq "ERROR_FILE_EXISTS") {
            # WSL found a file at the target after our check found none: another
            # import, or another own distro on the same path. Named, never
            # deleted (S7).
            $raceState = Get-TargetState -Path $target
            if ($raceState -eq "Present") {
                Write-DiskInTheWay -Path $target -Folder $InstallRoot
            } else {
                Write-DiskInTheWay -Path $target -Folder $InstallRoot -OwnerUnknown
            }
            exit 13
        }
        if ($failClass -eq "hypervisor") {
            Write-HypervisorRemedy -Text $importOut
        } else {
            Write-Host "   Prüfen Sie: Antivirus-Ausnahme, genug Speicherplatz, WSL2 aktiviert, Zielordner nicht komprimiert oder verschlüsselt." -ForegroundColor Red
        }
        # 11, not 1, for the hypervisor class — finalize_install.ps1 maps it to
        # its own $EXIT_VIRT and the GUI turns that into the German reboot/BIOS
        # dialog. Exactly mirrors the `exit 12` consent refusal above: Inno's
        # [Run] Step 4 ignores exit codes, so this code is finalize-only.
        if ($failClass -eq "hypervisor") { exit 11 }
        exit 1
    }
    Write-OK "Distro imported"

    # Read back the baked version marker so the NEXT upgrade can skip. A
    # missing marker (rootfs built before the stamp existed, or an unstamped
    # dev build) is only a warning — that upgrade will re-import once more.
    try {
        $markerVer = ((wsl -d $DistroName -- cat /etc/edubotics-rootfs-version 2>&1 | Out-String) -replace "`0", "").Trim()
        if ($LASTEXITCODE -eq 0 -and $markerVer) {
            Write-OK "Rootfs-Versionsstempel: $markerVer"
        } else {
            Write-Warn "Rootfs ohne Versionsstempel (Dev-Build?) — das nächste Upgrade importiert erneut."
        }
    } catch {
        Write-Warn "Rootfs-Versionsstempel konnte nicht gelesen werden."
    }
}

# Boot the distro (its wsl.conf [boot] command is /usr/local/bin/start-dockerd.sh,
# NOT systemd — systemd is unreliable on a custom-imported rootfs) and wait for dockerd.
#
# Wait-DockerReady is the SINGLE source of truth for dockerd readiness — VM ping,
# exit-code-only polling (180 s: 60 s was tight on 5400 RPM HDDs and when
# Controlled Folder Access added latency), the start-dockerd.sh fallback (30 s),
# and the stderr->FILE probe that keeps `docker info`'s healthy-daemon warning out
# of the PowerShell streams. Until 2026-07-19 this script kept a full INLINE COPY
# of all of it, differing only by its $lastErr reporting path — two divergent
# implementations of safety-critical readiness logic, one of which nobody would
# remember to fix. The $lastErr path now lives in the helper as -LastError, and
# -ShowProgress reproduces the per-poll German progress line this script printed.
$readyHelper = Join-Path $PSScriptRoot 'wsl_docker_ready.ps1'
if (-not (Test-Path $readyHelper)) {
    Write-FAIL "Die Datei wsl_docker_ready.ps1 fehlt in $PSScriptRoot."
    Write-Host "   Die Installation ist unvollständig. Bitte den EduBotics-Installer erneut ausführen." -ForegroundColor Red
    exit 1
}
. $readyHelper

Write-Step "Starting EduBotics-Umgebung..."
$dockerErr = ""
if (-not (Wait-DockerReady -DistroName $DistroName -LastError ([ref]$dockerErr) -ShowProgress)) {
    Write-FAIL "Docker-Engine konnte nicht gestartet werden."
    Write-Host "   Fehler: $dockerErr" -ForegroundColor Red
    Write-Host "   Diagnose: wsl -d $DistroName -- tail -n 50 /var/log/dockerd.log" -ForegroundColor Red
    exit 1
}

Write-OK "Docker-Engine läuft in $DistroName"

# Sanity: show docker version inside the distro so install logs are useful
try {
    $ver = wsl -d $DistroName -- docker --version 2>&1
    Write-Host "   $ver" -ForegroundColor Gray
} catch { }

Write-Step "EduBotics-Umgebung bereit."

# Explicit success — mirrors pull_images.ps1. Without this, the script's exit
# code falls through to the COSMETIC `docker --version` probe above: under
# EAP=Continue a non-throwing native failure never enters the catch and never
# resets $LASTEXITCODE, and Write-Step is a Write-Host (no effect on it). A
# transient wsl/distro hiccup in that one log line therefore made
# finalize_install.ps1 report "Rootfs-Import fehlgeschlagen" over an import that
# actually succeeded.
exit 0
