# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Runs ONE command of the proof workflow's Windows leg as a freshly created LOCAL STANDARD USER
# (spec C, C4-01; .github/workflows/native-proof.yml, job native-windows). A test that passed as
# the runner's administrator says nothing about a school PC.
#
# Spec B's harness (native\spikes\windows\run_as_standard_user.ps1, B04) runs the spikes of a
# group and nothing else, and native\spikes is spec B's; this runner uses its proven mechanism for
# one arbitrary command (main spec §3.1: "C writes native/ci/run_as_standard_user.ps1"): a user
# with a random 24-character password that is masked before anything could print it and never
# reaches a file or a command line, "Log on as a batch job" granted and revoked again, a
# password-logon scheduled task with RunLevel Limited at normal priority (-Priority 4, what a
# student's own process has), and the user, its profile and the task deleted in a finally.
#
# The task runs a generated launcher, <Work>\<name>.cmd, that sets the -Environment variables (and
# EDUBOTICS_PROOF_USER, the account's name),
# changes to -WorkingDirectory, runs native\ci\probe_stage.py with the same interpreter and flags
# (can this account read every file on that sys.path, and where does `-m NAME` resolve) and only
# then `<Python> -I -X utf8 <Arguments>`, both with stdout and stderr in -Log; this runner prints
# the log and exits with the command's exit code. Every value is checked against the characters
# cmd.exe would interpret, so the launcher runs exactly what was asked.
#
#   run_proof_as_standard_user.ps1 -Name <task> -Python <exe> -WorkingDirectory <dir>
#       -Arguments <arg>[,<arg>...] -Log <file> -Work <dir> -TimeoutSeconds <n>
#       [-Environment NAME=value[,...]] [-ReadPath <dir>[,...]]
#
# Windows PowerShell 5.1, elevated. Exit codes: the command's own; 120 a bad argument or not
# elevated; 121 the working directory could not be entered; 122 the account cannot use the
# interpreter's stage (the probe's report is in the log; the command never ran); 124 the command
# passed its bound (it and every process of the user are stopped);
# 125 the user or the task could not be set up; 126 the task never started.

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-z][a-z0-9-]{1,40}$')][string]$Name,
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$WorkingDirectory,
    [Parameter(Mandatory = $true)][string[]]$Arguments,
    [Parameter(Mandatory = $true)][string]$Log,
    [Parameter(Mandatory = $true)][string]$Work,
    [Parameter(Mandatory = $true)][ValidateRange(60, 21600)][int]$TimeoutSeconds,
    [string[]]$Environment = @(),
    [string[]]$ReadPath = @()
)

$ErrorActionPreference = 'Continue'
Set-StrictMode -Version 2.0

$TaskPath = '\EduBoticsProof\'
$UserName = 'ebproof1'
$ProbeScript = Join-Path $PSScriptRoot 'probe_stage.py'

# Write-Host, never Write-Output: a function's output is its return value, and a log line must not
# become part of one.
function Say([string]$text) { Write-Host ("[proof-user] " + $text) }

function Test-Elevated {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Assert-CmdSafe([string]$What, [string]$Value) {
    # The launcher is a .cmd file read in the OEM code page: printable ASCII only, none of the
    # characters cmd.exe would interpret, and no trailing backslash (it would escape the closing
    # quote for the C runtime's argument parser).
    if ($Value -match '[^\x20-\x7E]' -or $Value -match '["%^&|<>!]' -or $Value.EndsWith('\')) {
        throw "$What is not safe in a .cmd line: $Value"
    }
}

function New-ProofPassword {
    # 24 characters from four classes (Windows' complexity rule), from the OS's CSPRNG. No '%': the
    # runner unescapes %25, %0D and %0A in a command's data, so ::add-mask:: would register another
    # string; no '$', backtick or quote either (PowerShell strings).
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
public static class EbProofLsa {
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
    if (-not ('EbProofLsa' -as [type])) { Add-Type -TypeDefinition $LsaSource -Language CSharp }
    $code = [EbProofLsa]::Change($Sid, 'SeBatchLogonRight', $Add)
    if ($code -ne 0 -and $Add) { throw "SeBatchLogonRight for $Sid failed (Win32 error $code)" }
}

function Remove-ProofUser([string]$User) {
    $u = Get-LocalUser -Name $User -ErrorAction SilentlyContinue
    if ($null -eq $u) { return }
    $sid = $u.SID.Value
    try { Set-BatchLogonRight $sid $false } catch { Say "revoking the batch right of $User failed: $($_.Exception.Message)" }
    Remove-LocalUser -Name $User -ErrorAction SilentlyContinue
    Get-CimInstance -ClassName Win32_UserProfile -ErrorAction SilentlyContinue |
        Where-Object { $_.SID -eq $sid } |
        ForEach-Object { Remove-CimInstance -InputObject $_ -ErrorAction SilentlyContinue }
}

function Grant([string]$Path, [string]$Sid, [string]$Rights) {
    $null = & icacls.exe $Path /grant ("*{0}:(OI)(CI){1}" -f $Sid, $Rights) /Q
    if ($LASTEXITCODE -ne 0) { throw "icacls grant $Rights on $Path failed ($LASTEXITCODE)" }
}

function Write-Launcher([string]$Path) {
    # EDUBOTICS_PROOF_USER names the account the command runs as (a test checks its own token).
    $lines = @('@echo off', ('set "EDUBOTICS_PROOF_USER={0}"' -f $UserName))
    foreach ($pair in $Environment) {
        if ($pair -notmatch '^[A-Z][A-Z0-9_]*=') { throw "-Environment takes NAME=value, not $pair" }
        Assert-CmdSafe '-Environment' $pair
        $lines += ('set "{0}"' -f $pair)
    }
    $lines += ('cd /d "{0}"' -f $WorkingDirectory)
    $lines += 'if errorlevel 1 exit /b 121'
    # The stage probe first, with the command's own interpreter and flags (so the same sys.path): an
    # account that cannot read the stage ends here with the paths named (exit 122), never as a puzzling
    # import error inside the command (run 49098577330).
    $probe = @($Python, '-I', '-X', 'utf8', $ProbeScript)
    if ($Arguments.Count -ge 2 -and $Arguments[0] -ceq '-m') { $probe += @('--module', $Arguments[1]) }
    $lines += ((($probe | ForEach-Object { '"' + $_ + '"' }) -join ' ') + (' 1> "{0}" 2>&1' -f $Log))
    $lines += 'if errorlevel 1 exit /b 122'
    $quoted = @($Python, '-I', '-X', 'utf8') + $Arguments | ForEach-Object { '"' + $_ + '"' }
    $lines += (($quoted -join ' ') + (' 1>> "{0}" 2>&1' -f $Log))
    $lines += 'exit /b %ERRORLEVEL%'
    [IO.File]::WriteAllLines($Path, [string[]]$lines, (New-Object System.Text.UTF8Encoding $false))
}

function Wait-ProofTask([string]$Task, [datetime]$Started, [datetime]$Deadline) {
    # The task's exit code; -1 when it never started (a logon failure shows in LastTaskResult);
    # $null when it passed its bound and was stopped.
    while ((Get-Date) -lt $Deadline) {
        Start-Sleep -Seconds 5
        $t = Get-ScheduledTask -TaskName $Task -TaskPath $TaskPath -ErrorAction SilentlyContinue
        $info = Get-ScheduledTaskInfo -TaskName $Task -TaskPath $TaskPath -ErrorAction SilentlyContinue
        if ($null -eq $t -or $null -eq $info) { continue }
        $ran = $info.LastRunTime -ge $Started.AddSeconds(-1)
        if ($t.State -ne 'Running' -and $ran) { return [int64]$info.LastTaskResult }
        if ($t.State -ne 'Running' -and -not $ran -and ((Get-Date) - $Started).TotalSeconds -gt 60) {
            Say ("{0} did not start (last result 0x{1:x8})" -f $Task, [int64]$info.LastTaskResult)
            return [int64]-1
        }
    }
    Stop-ScheduledTask -TaskName $Task -TaskPath $TaskPath -ErrorAction SilentlyContinue
    return $null
}

function Write-BoundNotice([string]$What, [double]$Seconds, [int]$Bound) {
    # A bound is at least twice the worst measured time (owner rule 2026-12-13). A command that took over
    # half of it says so where a reader of the run sees it, and fails nothing.
    if (2 * $Seconds -gt $Bound) {
        Write-Host ("::notice title=Raise a bound::{0} took {1} s of its bound of {2} s, over half: raise the bound (native/ci/README.md, Budget)" -f $What, [math]::Ceiling($Seconds), $Bound)
    }
}

# ---------------------------------------------------------------------------------------------

if (-not (Test-Elevated)) { Write-Error 'run_proof_as_standard_user.ps1 creates a user: run it elevated (the GitHub runner is).'; exit 120 }
try {
    foreach ($value in @($Python, $WorkingDirectory, $Log, $Work, $ProbeScript) + $Arguments) { Assert-CmdSafe 'an argument' $value }
    foreach ($path in @($Python, $WorkingDirectory, $Work, $ProbeScript)) {
        if (-not (Test-Path -LiteralPath $path)) { throw "no such path: $path" }
    }
} catch {
    Write-Error $_.Exception.Message
    exit 120
}

$password = $null
$exitCode = 125
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
try {
    Remove-ProofUser $UserName
    $password = New-ProofPassword
    # The runner hides the value from every later log line; this line itself is consumed, not shown.
    if ($env:GITHUB_ACTIONS -eq 'true') { Write-Output "::add-mask::$password" }
    $secure = ConvertTo-SecureString -String $password -AsPlainText -Force
    New-LocalUser -Name $UserName -Password $secure -AccountNeverExpires -PasswordNeverExpires `
        -UserMayNotChangePassword -Description 'EduBotics proof user (temporary)' -ErrorAction Stop | Out-Null
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $UserName -ErrorAction SilentlyContinue   # Users, by SID (any locale)
    $sid = (Get-LocalUser -Name $UserName).SID.Value
    Set-BatchLogonRight $sid $true
    Say "created standard user $UserName"

    Grant $repoRoot $sid 'RX'
    foreach ($path in $ReadPath) { Grant $path $sid 'RX' }
    Grant $Work $sid 'M'
    $logDir = Split-Path -Parent $Log
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    Grant $logDir $sid 'M'

    $launcher = Join-Path $Work ($Name + '.cmd')
    Write-Launcher $launcher
    $action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\cmd.exe') `
        -Argument ('/d /c "{0}"' -f $launcher) -WorkingDirectory $Work
    # -Priority 4: NORMAL_PRIORITY_CLASS with normal I/O and memory priority, what a student's own
    # process has; Task Scheduler's default 7 is BELOW_NORMAL and every child inherits it.
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Seconds ($TimeoutSeconds + 60)) `
        -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Priority 4
    # -User with -Password is TASK_LOGON_PASSWORD; RunLevel Limited = no elevation.
    Register-ScheduledTask -TaskName $Name -TaskPath $TaskPath -Action $action -Settings $settings `
        -User $UserName -Password $password -RunLevel Limited -Force -ErrorAction Stop | Out-Null
    $password = $null
    $started = Get-Date
    Start-ScheduledTask -TaskName $Name -TaskPath $TaskPath -ErrorAction Stop
    Say "running $Name as $UserName (bound $TimeoutSeconds s)"
    $result = Wait-ProofTask $Name $started $started.AddSeconds($TimeoutSeconds)
    if ($null -eq $result) { Say "$Name passed its bound and was stopped"; $exitCode = 124 }
    elseif ($result -eq -1) { $exitCode = 126 }
    elseif ($result -eq 122) { Say "$Name did not run: $UserName cannot use the interpreter's stage (the probe's report follows)"; $exitCode = 122 }
    else { Say "$Name ended with exit code $result"; $exitCode = [int]$result; Write-BoundNotice $Name ((Get-Date) - $started).TotalSeconds $TimeoutSeconds }
} catch {
    Say "setup failed: $($_.Exception.Message)"
    $exitCode = 125
} finally {
    $password = $null
    Get-ScheduledTask -TaskPath $TaskPath -ErrorAction SilentlyContinue | ForEach-Object {
        Stop-ScheduledTask -InputObject $_ -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -InputObject $_ -Confirm:$false -ErrorAction SilentlyContinue
    }
    # A task stopped at its bound leaves its children (Python, the xdist workers) running.
    Get-Process -IncludeUserName -ErrorAction SilentlyContinue |
        Where-Object { $_.UserName -and $_.UserName.EndsWith('\' + $UserName) } |
        ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
    Remove-ProofUser $UserName
    Say 'user, profile, processes and task removed'
}

if (Test-Path -LiteralPath $Log) {
    Write-Host "----- $Log -----"
    Get-Content -LiteralPath $Log -Encoding UTF8 | ForEach-Object { Write-Host $_ }
}
exit $exitCode
