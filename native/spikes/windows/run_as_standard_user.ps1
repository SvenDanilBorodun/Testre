# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The Windows spike harness (spec B, B04; appendix proofs §3.2). Run ELEVATED (the GitHub runner's
# administrator): it creates two temporary LOCAL STANDARD USERS, ebspike1 and ebspike2, with random
# 24-character passwords that are never printed (on GitHub they are masked with ::add-mask:: before
# anything else could print them), runs every spike of one group as ebspike1 through a scheduled task
# (password logon, RunLevel Limited), a spike's companion at the same time as ebspike2, waits for each
# within its bound from groups.json, and deletes the users, their profiles and the tasks again. Every
# spike judges its own token first (no Administrators group, Medium integrity) and writes its record
# into -Records itself; this script writes no record and judges no verdict (spike_common.py summarize
# does, in the workflow's next step).
#
#   run_as_standard_user.ps1 -Group platform|stack|sandbox [-Context github] [-Records <dir>]
#                            [-WorkRoot <dir>] [-Seq <n>]
#
# Windows PowerShell 5.1 (the LocalAccounts module is native there). Exit codes: 0 every spike of the
# group ran to its end or its bound; 2 a bad argument or not elevated; 3 the group has no spike on
# this branch; 4 the pinned interpreter could not be fetched or did not match its sha256; 5 a user or
# a task could not be set up.

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidateSet('platform', 'stack', 'sandbox')][string]$Group,
    [ValidateSet('github')][string]$Context = 'github',
    [string]$Records = '',
    [string]$WorkRoot = '',
    [int]$Seq = 0
)

$ErrorActionPreference = 'Continue'
# Windows PowerShell 5.1 draws a progress bar per received block, which slows a download tenfold.
$ProgressPreference = 'SilentlyContinue'
Set-StrictMode -Version 2.0

$SpikeDir = $PSScriptRoot
$RepoRoot = (Resolve-Path (Join-Path $SpikeDir '..\..\..')).Path
if (-not $Records) { $Records = Join-Path (Get-Location).Path 'spike-records' }
# Short on purpose: spike S9 builds a 250-character root below it.
if (-not $WorkRoot) { $WorkRoot = Join-Path $env:SystemDrive 'ebspike' }
if ($Seq -le 0) { if ($env:GITHUB_RUN_NUMBER) { $Seq = [int]$env:GITHUB_RUN_NUMBER } else { $Seq = 1 } }
$TaskPath = '\EduBoticsSpikes\'
$Users = @('ebspike1', 'ebspike2')

# Write-Host, never Write-Output: a function's output is its return value, and a log line must not
# become part of one.
function Say([string]$text) { Write-Host ("[harness] " + $text) }

function Test-Elevated {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function New-SpikePassword {
    # 24 characters from four classes (Windows' complexity rule), from the OS's CSPRNG. No '%': the
    # runner unescapes %25, %0D and %0A in a command's data, so ::add-mask:: would register another
    # string (review CI-17); no '$', backtick or quote either (PowerShell strings).
    $sets = @('ABCDEFGHJKLMNPQRSTUVWXYZ', 'abcdefghijkmnopqrstuvwxyz', '23456789', '#+-=?@_')
    $all = -join $sets
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $bytes = New-Object byte[] 96
    $rng.GetBytes($bytes)
    $chars = New-Object System.Collections.Generic.List[char]
    for ($i = 0; $i -lt 4; $i++) { $chars.Add($sets[$i][$bytes[$i] % $sets[$i].Length]) }
    for ($i = 4; $i -lt 24; $i++) { $chars.Add($all[$bytes[$i] % $all.Length]) }
    for ($i = $chars.Count - 1; $i -gt 0; $i--) {
        $j = $bytes[24 + $i] % ($i + 1)
        $t = $chars[$i]; $chars[$i] = $chars[$j]; $chars[$j] = $t
    }
    $rng.Dispose()
    return (-join $chars)
}

$LsaSource = @'
using System;
using System.Runtime.InteropServices;
using System.Security.Principal;
public static class EbSpikeLsa {
    [StructLayout(LayoutKind.Sequential)] struct LSA_UNICODE_STRING { public ushort Length; public ushort MaximumLength; public IntPtr Buffer; }
    [StructLayout(LayoutKind.Sequential)] struct LSA_OBJECT_ATTRIBUTES { public int Length; public IntPtr RootDirectory; public IntPtr ObjectName; public uint Attributes; public IntPtr SecurityDescriptor; public IntPtr SecurityQualityOfService; }
    [DllImport("advapi32.dll")] static extern uint LsaOpenPolicy(IntPtr systemName, ref LSA_OBJECT_ATTRIBUTES attrs, uint access, out IntPtr handle);
    [DllImport("advapi32.dll")] static extern uint LsaAddAccountRights(IntPtr handle, byte[] sid, LSA_UNICODE_STRING[] rights, uint count);
    [DllImport("advapi32.dll")] static extern uint LsaRemoveAccountRights(IntPtr handle, byte[] sid, bool all, LSA_UNICODE_STRING[] rights, uint count);
    [DllImport("advapi32.dll")] static extern uint LsaClose(IntPtr handle);
    [DllImport("advapi32.dll")] static extern uint LsaNtStatusToWinError(uint status);
    public static uint Change(string sid, string right, bool add) {
        var attrs = new LSA_OBJECT_ATTRIBUTES();
        attrs.Length = Marshal.SizeOf(attrs);
        IntPtr handle;
        uint status = LsaOpenPolicy(IntPtr.Zero, ref attrs, 0x00000810, out handle);   // CREATE_ACCOUNT | LOOKUP_NAMES
        if (status != 0) return LsaNtStatusToWinError(status);
        var name = new LSA_UNICODE_STRING();
        name.Buffer = Marshal.StringToHGlobalUni(right);
        name.Length = (ushort)(right.Length * 2);
        name.MaximumLength = (ushort)(right.Length * 2 + 2);
        try {
            var s = new SecurityIdentifier(sid);
            var bin = new byte[s.BinaryLength];
            s.GetBinaryForm(bin, 0);
            var rights = new LSA_UNICODE_STRING[] { name };
            status = add ? LsaAddAccountRights(handle, bin, rights, 1) : LsaRemoveAccountRights(handle, bin, false, rights, 1);
            return status == 0 ? 0 : LsaNtStatusToWinError(status);
        } finally {
            Marshal.FreeHGlobal(name.Buffer);
            LsaClose(handle);
        }
    }
}
'@

function Set-BatchLogonRight([string]$Sid, [bool]$Add) {
    # A password-logon task needs "Log on as a batch job" (SeBatchLogonRight). Granted explicitly
    # (idempotent) and revoked before the user is deleted, so no orphaned SID stays in the policy.
    if (-not ('EbSpikeLsa' -as [type])) { Add-Type -TypeDefinition $LsaSource -Language CSharp }
    $code = [EbSpikeLsa]::Change($Sid, 'SeBatchLogonRight', $Add)
    if ($code -ne 0 -and $Add) { throw "SeBatchLogonRight for $Sid failed (Win32 error $code)" }
}

function Remove-SpikeUser([string]$Name) {
    $u = Get-LocalUser -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $u) { return }
    $sid = $u.SID.Value
    try { Set-BatchLogonRight $sid $false } catch { Say "revoking the batch right of $Name failed: $($_.Exception.Message)" }
    Remove-LocalUser -Name $Name -ErrorAction SilentlyContinue
    Get-CimInstance -ClassName Win32_UserProfile -ErrorAction SilentlyContinue |
        Where-Object { $_.SID -eq $sid } |
        ForEach-Object { Remove-CimInstance -InputObject $_ -ErrorAction SilentlyContinue }
}

function Grant([string]$Path, [string]$Sid, [string]$Rights) {
    $null = & icacls.exe $Path /grant ("*{0}:(OI)(CI){1}" -f $Sid, $Rights) /Q
    if ($LASTEXITCODE -ne 0) { throw "icacls grant $Rights on $Path failed ($LASTEXITCODE)" }
}

function Get-Runtime([string]$Root) {
    $pin = Get-Content -Raw -LiteralPath (Join-Path $SpikeDir 'stack\runtime.json') | ConvertFrom-Json
    $dir = Join-Path $Root 'runtime'
    $python = Join-Path $dir ($pin.archive_root + '\python.exe')
    if (Test-Path -LiteralPath $python) { return $python }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $archive = Join-Path $Root $pin.file
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Say "downloading $($pin.implementation) $($pin.version)"
    Invoke-WebRequest -UseBasicParsing -Uri $pin.url -OutFile $archive
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
    if ($hash -ne $pin.sha256) { throw "the interpreter archive hashes to $hash, the pin says $($pin.sha256)" }
    & tar.exe -xzf $archive -C $dir
    if ($LASTEXITCODE -ne 0) { throw "tar.exe could not unpack the interpreter ($LASTEXITCODE)" }
    Remove-Item -LiteralPath $archive -Force
    return $python
}

function Get-ContextFacts {
    $cv = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $image = $null
    # ImageOS is the runner image's own name: win25, or a variant such as win25-vs2026 (the label
    # windows-2025 has served the vs2026 variant since December 2026; runner-images locals.windows.pkr.hcl).
    if ($env:ImageOS -match '^win(\d\d)(-[0-9a-z]+)?$' -and $env:ImageVersion) {
        $image = ('windows-20{0}{1} {2}' -f $Matches[1], $Matches[2], $env:ImageVersion)
    } elseif ($env:ImageOS -or $env:ImageVersion) {
        Say "runner image not recognised: ImageOS '$($env:ImageOS)', ImageVersion '$($env:ImageVersion)'"
    }
    $defender = $null
    try { $defender = [bool](Get-MpComputerStatus -ErrorAction Stop).RealTimeProtectionEnabled } catch { $defender = $null }
    $commit = $env:GITHUB_SHA
    if (-not $commit) { $commit = (& git -C $RepoRoot rev-parse HEAD 2>$null) }
    return [ordered]@{
        runner_image      = $image
        os_build          = ('10.0.{0}.{1}' -f $cv.CurrentBuildNumber, $cv.UBR)
        edition           = [string]$cv.EditionID
        defender_realtime = $defender
        commit            = [string]$commit
    }
}

function Quote([string]$s) { return '"' + $s + '"' }

function Start-SpikeTask([string]$Name, [string]$User, [string]$Password, [string]$Python, [string[]]$Arguments, [int]$TimeoutS, [string]$WorkDir) {
    $argLine = (@('-I', '-X', 'utf8') + $Arguments | ForEach-Object { Quote $_ }) -join ' '
    $action = New-ScheduledTaskAction -Execute $Python -Argument $argLine -WorkingDirectory $WorkDir
    # -Priority 4: NORMAL_PRIORITY_CLASS with normal I/O and memory priority, what a student's own process
    # has. The default (7) is BELOW_NORMAL with low I/O and memory priority, and a child inherits it: in
    # sandbox run 48867783949 S3's tick and both its loads ran at one priority (Task Scheduler's Priority
    # element).
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Seconds ($TimeoutS + 60)) `
        -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Priority 4
    # -User with -Password is TASK_LOGON_PASSWORD (LogonType Password); RunLevel Limited = no elevation.
    Register-ScheduledTask -TaskName $Name -TaskPath $TaskPath -Action $action -Settings $settings `
        -User $User -Password $Password -RunLevel Limited -Force -ErrorAction Stop | Out-Null
    $started = Get-Date
    Start-ScheduledTask -TaskName $Name -TaskPath $TaskPath -ErrorAction Stop
    return $started
}

function Wait-SpikeTask([string]$Name, [datetime]$Started, [datetime]$Deadline) {
    # The task's exit code; -1 when it never started (a logon failure shows in LastTaskResult);
    # $null when it passed its bound and was stopped.
    while ((Get-Date) -lt $Deadline) {
        Start-Sleep -Seconds 2
        $task = Get-ScheduledTask -TaskName $Name -TaskPath $TaskPath -ErrorAction SilentlyContinue
        $info = Get-ScheduledTaskInfo -TaskName $Name -TaskPath $TaskPath -ErrorAction SilentlyContinue
        if ($null -eq $task -or $null -eq $info) { continue }
        $ran = $info.LastRunTime -ge $Started.AddSeconds(-1)
        if ($task.State -ne 'Running' -and $ran) { return [int64]$info.LastTaskResult }
        if ($task.State -ne 'Running' -and -not $ran -and ((Get-Date) - $Started).TotalSeconds -gt 60) {
            Say ("{0} did not start (last result 0x{1:x8})" -f $Name, [int64]$info.LastTaskResult)
            return [int64]-1
        }
    }
    Stop-ScheduledTask -TaskName $Name -TaskPath $TaskPath -ErrorAction SilentlyContinue
    return $null
}

# ---------------------------------------------------------------------------------------------

if (-not (Test-Elevated)) { Write-Error 'run_as_standard_user.ps1 creates users: run it elevated (the GitHub runner is).'; exit 2 }

$groups = (Get-Content -Raw -LiteralPath (Join-Path $SpikeDir 'groups.json') | ConvertFrom-Json).groups
$spikes = @($groups.$Group | Where-Object { $_.runs_in -contains $Context })
if ($spikes.Count -eq 0) {
    Say "group '$Group' has no spike that runs in '$Context' on this branch (the sandbox group is B05's)."
    exit 3
}

try { $python = Get-Runtime $WorkRoot } catch { Say "interpreter: $($_.Exception.Message)"; exit 4 }

$passwords = @{}
$sids = @{}
$exitCode = 0
New-Item -ItemType Directory -Force -Path $Records, $WorkRoot | Out-Null
try {
    foreach ($name in $Users) {
        Remove-SpikeUser $name
        $pw = New-SpikePassword
        # The runner hides the value from every later log line; this line itself is consumed, not shown.
        if ($env:GITHUB_ACTIONS -eq 'true') { Write-Output "::add-mask::$pw" }
        $passwords[$name] = $pw
        $secure = ConvertTo-SecureString -String $pw -AsPlainText -Force
        New-LocalUser -Name $name -Password $secure -AccountNeverExpires -PasswordNeverExpires `
            -UserMayNotChangePassword -Description 'EduBotics spike user (temporary)' -ErrorAction Stop | Out-Null
        Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $name -ErrorAction SilentlyContinue   # Users, by SID (any locale)
        $sids[$name] = (Get-LocalUser -Name $name).SID.Value
        Set-BatchLogonRight $sids[$name] $true
        Say "created standard user $name"
    }

    $work = Join-Path $WorkRoot 'work'
    $rendezvous = Join-Path $WorkRoot 'rendezvous'
    New-Item -ItemType Directory -Force -Path $work, $rendezvous | Out-Null
    foreach ($name in $Users) {
        Grant $RepoRoot $sids[$name] 'RX'
        Grant $WorkRoot $sids[$name] 'RX'
        Grant $work $sids[$name] 'M'
        Grant $rendezvous $sids[$name] 'M'
    }
    Grant $Records $sids['ebspike1'] 'M'
    $facts = Get-ContextFacts
    $factsPath = Join-Path $Records 'context.json'
    [IO.File]::WriteAllText($factsPath, ($facts | ConvertTo-Json), (New-Object System.Text.UTF8Encoding $false))

    foreach ($s in $spikes) {
        $script = Join-Path $SpikeDir $s.script
        $common = @($script, '--context', $Context, '--out', $Records, '--work', $work, '--facts', $factsPath,
                    '--commit', [string]$facts.commit, '--seq', [string]$Seq)
        $companion = $null
        if ($s.PSObject.Properties.Name -contains 'companion' -and $null -ne $s.companion) { $companion = $s.companion }
        if ($null -ne $companion) {
            $rv = Join-Path $rendezvous $s.spike
            New-Item -ItemType Directory -Force -Path $rv | Out-Null
            $common += @('--rendezvous', $rv)
        }
        $task = 'spike-' + $s.spike
        Say "running $($s.spike) as ebspike1 (bound $($s.timeout_s) s)"
        $cStarted = $null
        try {
            $started = Start-SpikeTask $task 'ebspike1' $passwords['ebspike1'] $python $common ([int]$s.timeout_s) $work
            if ($null -ne $companion) {
                $cArgs = $common + @($companion.args)
                $cStarted = Start-SpikeTask ($task + '-companion') $companion.user $passwords[$companion.user] $python $cArgs ([int]$companion.timeout_s) $work
                Say "companion of $($s.spike) runs as $($companion.user)"
            }
        } catch {
            Say "could not start $($s.spike): $($_.Exception.Message)"
            $exitCode = 5
            continue
        }
        $result = Wait-SpikeTask $task $started $started.AddSeconds([int]$s.timeout_s)
        if ($null -eq $result) { Say "$($s.spike) passed its bound and was stopped"; $exitCode = [Math]::Max($exitCode, 1) }
        else { Say "$($s.spike) ended with exit code $result" }
        if ($null -ne $cStarted) {
            $cResult = Wait-SpikeTask ($task + '-companion') $cStarted (Get-Date).AddSeconds(60)
            Say "companion of $($s.spike) ended with $cResult"
            Unregister-ScheduledTask -TaskName ($task + '-companion') -TaskPath $TaskPath -Confirm:$false -ErrorAction SilentlyContinue
        }
        Unregister-ScheduledTask -TaskName $task -TaskPath $TaskPath -Confirm:$false -ErrorAction SilentlyContinue
    }
} catch {
    Say "setup failed: $($_.Exception.Message)"
    $exitCode = 5
} finally {
    Get-ScheduledTask -TaskPath $TaskPath -ErrorAction SilentlyContinue | ForEach-Object {
        Stop-ScheduledTask -InputObject $_ -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -InputObject $_ -Confirm:$false -ErrorAction SilentlyContinue
    }
    foreach ($name in $Users) { Remove-SpikeUser $name }
    $passwords.Clear()
    Say 'users, profiles and tasks removed'
}
exit $exitCode
