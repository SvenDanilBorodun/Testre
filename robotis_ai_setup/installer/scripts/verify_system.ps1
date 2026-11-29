# verify_system.ps1 — Post-install validation
#
# Verifies the EduBotics WSL2 distro is up, Docker engine runs inside it, and
# the 3 images are pulled. Does NOT check for Docker Desktop on the host.

param(
    [string]$DistroName = "EduBotics"
)

$ErrorActionPreference = "Continue"

# ── Post-MSI PATH refresh ──────────────────────────────────────────────────
# verify runs from the same Inno install session that just installed the
# usbipd-win MSI. This powershell.exe inherited explorer.exe's PATH from BEFORE
# the MSI landed, so a bare `usbipd` may not resolve yet — which would make the
# usbipd probe below FAIL on a perfectly good install (false negative). Recompose
# $env:Path from the machine + user registry first, exactly like
# configure_usbipd.ps1 / bind_devices.ps1 do, so verify checks reality.
try {
    $machinePath = [System.Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath    = [System.Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (@($machinePath, $userPath) | Where-Object { $_ }) -join ";"
} catch { }

# Mirror the diagnostics sink used by install_prerequisites.ps1 + configure_usbipd.ps1
# so the verify step also leaves evidence behind for support. %ProgramData%, not
# %LOCALAPPDATA% — see the rationale in install_prerequisites.ps1. Unlike the
# other consumers this script also runs UN-elevated (the "Installation prüfen"
# Start-menu shortcut), so the ACL grant may well fail here; that is fine, an
# elevated installer step created the directory with the right ACL already.
# The `logs` LEAF and the scope ("this folder and files", never the subtree) are
# both load-bearing: %ProgramData%\EduBotics is the PARENT of the WSL install
# root and must keep its default admin-only inherited ACL, or a standard user can
# pre-create …\EduBotics\wsl and own the distro's ext4.vhdx. See
# install_prerequisites.ps1 for the full rationale. Keep all six copies of this
# block identical.
$DiagDir = Join-Path $env:ProgramData "EduBotics\logs"
try {
    if (-not (Test-Path $DiagDir)) {
        New-Item -ItemType Directory -Path $DiagDir -Force | Out-Null
    }
    $DiagAcl = Get-Acl -Path $DiagDir
    $DiagUsers = New-Object System.Security.Principal.SecurityIdentifier("S-1-5-32-545")
    $DiagAcl.RemoveAccessRuleAll((New-Object System.Security.AccessControl.FileSystemAccessRule(
        $DiagUsers, "Modify", "Allow")))
    $DiagAcl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
        $DiagUsers, "Modify", "ObjectInherit", "NoPropagateInherit", "Allow")))
    Set-Acl -Path $DiagDir -AclObject $DiagAcl
} catch { }
$DiagLog = Join-Path $DiagDir "install_diagnostics.log"

function Write-Diag {
    param([string]$section, [string]$body)
    try {
        $ts = (Get-Date).ToString("o")
        Add-Content -Path $DiagLog -Value "`n=== $ts verify_system::$section ==="
        Add-Content -Path $DiagLog -Value $body
    } catch { }
}

function Write-Step  { param([string]$msg) Write-Host "`n>> $msg" -ForegroundColor Cyan }
function Write-OK    { param([string]$msg) Write-Host "   OK: $msg" -ForegroundColor Green }
function Write-FAIL  { param([string]$msg) Write-Host "   FAIL: $msg" -ForegroundColor Red }
function Write-WARN  { param([string]$msg) Write-Host "   WARN: $msg" -ForegroundColor Yellow }

$allOk = $true

# A pending reboot (install_prerequisites.ps1 wrote .reboot_required after a
# DISM 3010) legitimately defers the distro import + image pull to the
# post-reboot finalize — so a "distro missing / docker down / images absent"
# result here is EXPECTED, not a failure. Detect it so the summary reports a
# benign "reboot pending" instead of the alarming FAIL the pilot user saw.
#
# EXISTENCE OF THE FLAG IS NOT THE SIGNAL — finalize_install.ps1's header says it
# in bold: ".reboot_required is NOT an exit code, it means 'the deferred work is
# not finished'", which is true of every FAILED outcome too. finalize deliberately
# KEEPS the flag set on Fail-WithNextAction and on `exit $EXIT_FAILED`, so routing
# on existence reported "Ein Windows-Neustart steht noch aus" + exit 0 over a
# genuinely broken install, forever. Concretely: 14 GB free -> dism 3010 -> flag;
# the student reboots; the shared Test-RebootOutstanding correctly says the boot
# happened, Phase 1 then hard-fails on import's <20 GB disk precheck and keeps the
# flag; "Installation prüfen" then printed the reboot line and exited 0, and the
# real cause (disk space) was never surfaced.
#
# The ANSWER comes from virtualization_ready.ps1::Test-RebootOutstanding, and it
# is the same function finalize_install.ps1 asks. Until 2026-09-11 this script
# held its OWN copy of the logic while finalize held a DIFFERENT one, and the
# comment right here claimed they were "exactly" the same check. They were not:
# finalize asked the feature store for EnablePending, which `wsl --install
# --no-distribution` does not leave behind, so finalize imported into a dead
# hypervisor while THIS file would have deferred correctly on the identical
# state. Two implementations of one predicate, and the weaker one guarded the
# expensive operation. There is now one.
#
# The contract this branch needs is unchanged: $true only on PROOF (flag reason
# + no boot since it, a feature reading EnablePending, or flag-mtime newer than
# the last boot), and a read error must prefer the SAFE direction — fall through
# to the exit-1 branch rather than manufacture a benign verdict. Test-RebootOut-
# standing returns $false on every unreadable state, and $rebootPending keeps its
# $false DEFAULT so a missing helper lands there too. Note the branch is
# unreachable for the common benign case anyway (missing images are Write-WARN
# only and never clear $allOk), so it fires only on genuinely broken states.
$rebootPending = $false
$rebootFlagPath = Join-Path $PSScriptRoot ".reboot_required"
$rebootHelper = Join-Path $PSScriptRoot 'virtualization_ready.ps1'
if (Test-Path $rebootHelper) {
    . $rebootHelper
    $rebootState = Get-RebootState -FlagPath $rebootFlagPath
    $rebootPending = Test-RebootOutstanding -State $rebootState
    Write-Diag "reboot_flag" (("pending={0}" -f $rebootPending) + "`n" + (@($rebootState.Notes) -join "`n"))
} else {
    Write-Diag "reboot_flag" "virtualization_ready.ps1 not found next to this script — treating the install as FAILED rather than as a benign pending reboot"
}

Write-Step "Verifying EduBotics installation..."
Write-Host "   Diagnostics log: $DiagLog" -ForegroundColor Gray

# 1. WSL2
Write-Host "   Checking WSL2..." -ForegroundColor White
try {
    wsl --status *>$null
    if ($LASTEXITCODE -eq 0) { Write-OK "WSL2" } else { Write-FAIL "WSL2 not working"; $allOk = $false }
} catch { Write-FAIL "WSL2 not found"; $allOk = $false }

# 2. EduBotics distro registered
Write-Host "   Checking EduBotics distro..." -ForegroundColor White
$distroListed = $false
$distroState = ""
$distroHelper = Join-Path $PSScriptRoot 'wsl_distro_state.ps1'
if (Test-Path $distroHelper) {
    . $distroHelper
    $distroState = Get-EduBoticsDistroRegistration -DistroName $DistroName
    $distroListed = ($distroState -eq "Registered")
    Write-Diag "distro_registration" $distroState
} else {
    try {
        $out = wsl --list --quiet 2>&1
        foreach ($line in $out) {
            if (($line -replace "`0", "").Trim() -eq $DistroName) { $distroListed = $true; break }
        }
    } catch { }
}
if ($distroListed) {
    Write-OK "$DistroName distro registered"
} elseif ($distroState -eq "Unresponsive") {
    # WSL did not answer; "not found" would be a claim this script cannot make.
    Write-FAIL "WSL is not responding - cannot tell whether $DistroName is registered"
    $allOk = $false
} elseif ($distroState -eq "Absent") {
    # Since 2.41.4 the GUI sets the environment up for each Windows account at
    # its first start (un-elevated, into that account's own folder), so an
    # account without a distro is not yet set up — not a failed install. The
    # installer's Step 4 imports only for the account that ran Setup.
    Write-WARN "Für dieses Windows-Konto ist noch keine EduBotics-Umgebung eingerichtet — EduBotics richtet sie beim ersten Start ein."
} else {
    Write-FAIL "$DistroName distro not found"
    $allOk = $false
}

# 3. Docker engine inside the distro
Write-Host "   Checking Docker engine (inside $DistroName)..." -ForegroundColor White
if ($distroListed) {
    wsl -d $DistroName -- docker info *>$null 2>&1  # ps-readiness-retry-lint: allow (one-shot post-install diagnostic, records FAIL not exit 1)
    if ($LASTEXITCODE -eq 0) {
        Write-OK "Docker engine"
    } else {
        Write-FAIL "Docker engine not responding inside $DistroName"
        $allOk = $false
    }
} else {
    Write-WARN "Skipped (distro missing)"
}

# 4. usbipd reachable + policy contains VID 2F5D
Write-Host "   Checking usbipd..." -ForegroundColor White
$usbipdOk = $false
try {
    $ver = usbipd --version 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-OK "usbipd ($ver)"
        $usbipdOk = $true
        Write-Diag "usbipd_version" $ver
    } else {
        Write-FAIL "usbipd not reachable (exit $LASTEXITCODE)"
        $allOk = $false
    }
} catch {
    Write-FAIL "usbipd not found"
    $allOk = $false
}

if ($usbipdOk) {
    try {
        $policyOut = usbipd policy list 2>&1 | Out-String
        Write-Diag "usbipd_policy_list" $policyOut
        if ($policyOut -match "2F5D|2f5d|1[aA]86:55[dD]3") {
            Write-OK "usbipd policy contains an arm VID rule (2F5D / 1A86:55D3)"
        } else {
            Write-WARN "usbipd policy has no VID 2F5D rule — students may need admin rights to attach"
            Write-Host "   (Re-run scripts\configure_usbipd.ps1 as Administrator to fix.)" -ForegroundColor Yellow
        }
    } catch {
        Write-Diag "usbipd_policy_list" "raised: $_"
    }

    # USB bus reachability — does Windows itself see VID 2F5D right now?
    # This is the ground truth: if Windows can't enumerate the device,
    # nothing usbipd/WSL/Docker does will help.
    Write-Host "   Checking whether Windows currently sees ROBOTIS-Geräte..." -ForegroundColor White
    try {
        $pnp = Get-PnpDevice -PresentOnly -ErrorAction Stop |
               Where-Object { ($_.InstanceId -like '*VID_2F5D*') -or ($_.InstanceId -like '*VID_1A86&PID_55D3*') }
        if ($pnp) {
            $names = ($pnp | ForEach-Object { $_.FriendlyName }) -join ", "
            Write-OK "Windows sees ROBOTIS-Gerät(e): $names"
            Write-Diag "pnp_at_verify" ($pnp | Select-Object Status, Class, FriendlyName, InstanceId | Out-String)
        } else {
            Write-WARN "Windows currently sees no ROBOTIS-Gerät (VID 2F5D)"
            Write-Host "   This is normal if the arms are not plugged in yet." -ForegroundColor Gray
            Write-Host "   Plug them in and re-run this script to verify the full chain." -ForegroundColor Gray
            Write-Diag "pnp_at_verify" "no VID_2F5D devices present"
        }
    } catch {
        Write-Diag "pnp_at_verify" "Get-PnpDevice raised: $_"
    }

    # Also capture usbipd list at verify time so support has the snapshot.
    try {
        $listOut = usbipd list 2>&1 | Out-String
        Write-Diag "usbipd_list_at_verify" $listOut
    } catch { }
}

# 5. Docker images
# Read REGISTRY + IMAGE_TAG from docker/versions.env so this script checks
# the SAME bytes that docker-compose will run later.
# Path resolution: installed layout has {app}\docker\versions.env (parent of
# scripts dir); dev tree has it two levels up. Try installed first, fall
# back to dev. The previous "..\.." form only worked in dev — production
# installs silently always fell back to :latest.
Write-Host "   Checking Docker images..." -ForegroundColor White
# Primary registry default (GHCR). pull_images.ps1 re-tags any Docker Hub
# fallback pull to the primary name, so checking the primary ref finds the
# image regardless of which registry served it.
$registry = "ghcr.io/svendanilborodun"
$imageTag = "latest"
$AppRootForVersions = Split-Path -Parent $PSScriptRoot
$VersionsEnv = Join-Path $AppRootForVersions "docker\versions.env"
if (-not (Test-Path $VersionsEnv)) {
    $VersionsEnv = Join-Path $PSScriptRoot "..\..\docker\versions.env"
}
if (Test-Path $VersionsEnv) {
    Get-Content $VersionsEnv | ForEach-Object {
        if ($_ -match '^\s*IMAGE_TAG\s*=\s*(.+?)\s*$') { $imageTag = $Matches[1] }
        if ($_ -match '^\s*REGISTRY\s*=\s*(.+?)\s*$')  { $registry  = $Matches[1] }
    }
}
$images = @(
    "${registry}/open-manipulator:${imageTag}",
    "${registry}/physical-ai-server:${imageTag}",
    "${registry}/physical-ai-manager:${imageTag}",
    "${registry}/code-runner:${imageTag}"
)
if ($distroListed) {
    foreach ($image in $images) {
        wsl -d $DistroName -- docker image inspect $image *>$null 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-OK $image
        } else {
            Write-WARN "$image not pulled yet (will be pulled on first launch)"
        }
    }
} else {
    Write-WARN "Image check skipped (distro missing)"
}

# 6. GPU (optional)
Write-Host "   Checking NVIDIA GPU..." -ForegroundColor White
try {
    nvidia-smi *>$null
    if ($LASTEXITCODE -eq 0) { Write-OK "NVIDIA GPU detected" } else { Write-WARN "No NVIDIA GPU (CPU mode)" }
} catch { Write-WARN "No NVIDIA GPU (CPU mode will be used)" }

# 7. Install directory and required files
Write-Host "   Checking install directory..." -ForegroundColor White
# Derive install dir from script location — scripts/ is one level below {app}
$installDir = Split-Path -Parent $PSScriptRoot
$requiredFiles = @(
    @{ Path = "$installDir\docker\docker-compose.yml";                     Label = "docker-compose.yml" },
    @{ Path = "$installDir\docker\docker-compose.gpu.yml";                 Label = "docker-compose.gpu.yml" },
    @{ Path = "$installDir\docker\physical_ai_server\.s6-keep";            Label = "s6 autostart marker" },
    @{ Path = "$installDir\wsl_rootfs\edubotics-rootfs.tar.gz";            Label = "EduBotics WSL rootfs" }
)
foreach ($file in $requiredFiles) {
    if (Test-Path $file.Path) {
        Write-OK $file.Label
    } else {
        Write-FAIL "$($file.Label) not found at $($file.Path)"
        $allOk = $false
    }
}

# Summary
Write-Step "Verification complete!"
if ($allOk) {
    Write-Host "   All checks passed. You're ready to go!" -ForegroundColor Green
    Write-Diag "verify_summary" "PASS"
    exit 0
} elseif ($rebootPending) {
    # A reboot is pending (WSL feature enable / a prior servicing op) AND no boot
    # has happened since the flag was written — see the $rebootPending derivation
    # above; the flag's mere existence does NOT get here. The distro import +
    # image pull are deliberately deferred to the post-reboot finalize, so the
    # failed checks above are EXPECTED — report a benign reboot-pending state,
    # NOT a FAIL (which read as a broken install to the pilot user).
    Write-Host "   Ein Windows-Neustart steht noch aus." -ForegroundColor Yellow
    Write-Host "   Die EduBotics-Umgebung wird nach dem Neustart eingerichtet." -ForegroundColor Yellow
    Write-Diag "verify_summary" "REBOOT_PENDING (distro import + image pull deferred until after reboot)"
    exit 0
} else {
    # Audit H23: previously this branch logged a yellow warning and
    # exited 0, so Inno Setup's [Run] step considered the verify
    # successful and the installer reported a green checkmark on a
    # half-broken install. Propagating the failure exits the .iss
    # step non-zero so the installer can surface a German error /
    # offer to re-run prerequisites.
    Write-Host "   Some checks failed. Review the output above." -ForegroundColor Yellow
    Write-Host "   Full diagnostics: $DiagLog" -ForegroundColor Yellow
    Write-Diag "verify_summary" "FAIL"
    exit 1
}
