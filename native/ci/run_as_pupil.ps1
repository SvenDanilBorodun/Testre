# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Runs one program as a pupil sits before a PC: a local standard user with a profile of his own, on the desktop somebody is
# logged on to (spec C, C7-01; .github/workflows/native-build.yml). run_proof_as_standard_user.ps1 beside it starts a task in
# session 0, which has no desktop: an app whose window has to open cannot be judged there.
#
#   run_as_pupil.ps1 -Program <exe> -Arguments <arg>[,<arg>...] -Log <file> -TimeoutSeconds <n>
#                    [-Environment NAME=value[,...]] [-Keep] [-NoNetwork]
#
# The account „ebpupil“ is made at the first call and stays with everything it wrote while -Keep is given; the call without it
# deletes the account and its profile. The password is made here, kept for the account's life in a file only administrators
# read, and masked. -NoNetwork: Windows' firewall lets nothing of this account out while the program runs (and an attempt from
# inside is made first, so that a rule that does nothing is seen).
#
# Windows PowerShell 5.1, elevated. Exit codes: the program's own; 120 not elevated; 124 it passed its bound; 125 the account or
# the start failed; 127 the network was open.

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Program,
    [Parameter(Mandatory = $true)][string[]]$Arguments,
    [Parameter(Mandatory = $true)][string]$Log,
    [Parameter(Mandatory = $true)][ValidateRange(10, 7200)][int]$TimeoutSeconds,
    [string[]]$Environment = @(),
    [switch]$Keep,
    [switch]$NoNetwork
)

$ErrorActionPreference = 'Continue'
Set-StrictMode -Version 2.0
$UserName = 'ebpupil'
$Secret = Join-Path $env:ProgramData 'ebpupil.xml'
$Rule = 'EduBotics proof: the pupil has no network'

function Say([string]$text) { Write-Host ("[pupil] " + $text) }

function New-PupilPassword {
    $sets = @('ABCDEFGHJKLMNPQRSTUVWXYZ', 'abcdefghijkmnopqrstuvwxyz', '23456789', '#+-=?@_')
    $all = -join $sets
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $bytes = New-Object byte[] 24
    $rng.GetBytes($bytes)
    $rng.Dispose()
    $chars = for ($i = 0; $i -lt 24; $i++) { $set = if ($i -lt 4) { $sets[$i] } else { $all }; $set[$bytes[$i] % $set.Length] }
    return (-join $chars)
}

function Get-Pupil {
    # Export-Clixml keeps a SecureString under DPAPI: only this administrator, on this machine, reads it back.
    if ((Test-Path -LiteralPath $Secret) -and (Get-LocalUser -Name $UserName -ErrorAction SilentlyContinue)) { return (Import-Clixml -LiteralPath $Secret) }
    Remove-Pupil
    $password = New-PupilPassword
    if ($env:GITHUB_ACTIONS -eq 'true') { Write-Host "::add-mask::$password" }
    $secure = ConvertTo-SecureString -String $password -AsPlainText -Force
    New-LocalUser -Name $UserName -Password $secure -AccountNeverExpires -PasswordNeverExpires -Description 'EduBotics proof (temporary)' -ErrorAction Stop | Out-Null
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $UserName -ErrorAction SilentlyContinue      # Users, in any language of Windows
    $made = New-Object System.Management.Automation.PSCredential("$env:COMPUTERNAME\$UserName", $secure)
    $made | Export-Clixml -LiteralPath $Secret
    Say "made the standard user $UserName"
    return $made
}

function Remove-Pupil {
    Remove-Item -LiteralPath $Secret -Force -ErrorAction SilentlyContinue
    $user = Get-LocalUser -Name $UserName -ErrorAction SilentlyContinue
    if ($null -eq $user) { return }
    Get-Process -IncludeUserName -ErrorAction SilentlyContinue | Where-Object { $_.UserName -and $_.UserName.EndsWith('\' + $UserName) } |
        ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
    $sid = $user.SID.Value
    Remove-LocalUser -Name $UserName -ErrorAction SilentlyContinue
    Get-CimInstance -ClassName Win32_UserProfile -ErrorAction SilentlyContinue | Where-Object { $_.SID -eq $sid } |
        ForEach-Object { Remove-CimInstance -InputObject $_ -ErrorAction SilentlyContinue }
}

function Start-AsPupil($Who, [string]$File, [string[]]$Given, [string]$To) {
    $quoted = ($Given | ForEach-Object { if ($_ -match '[\s"]') { '"' + $_.Replace('"', '\"') + '"' } else { $_ } }) -join ' '
    $how = @{ FilePath = $File; Credential = $Who; LoadUserProfile = $true; WorkingDirectory = $env:SystemRoot; PassThru = $true
        RedirectStandardOutput = $To; RedirectStandardError = "$To.err"; ErrorAction = 'Stop' }
    if ($quoted) { $how.ArgumentList = $quoted }
    $started = Start-Process @how
    $null = $started.Handle                      # or ExitCode is empty once it has ended
    return $started
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 120 }

$code = 125
try {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Log) | Out-Null
    $who = Get-Pupil
    # The checkout is the runner's alone; what runs as the pupil may lie in it.
    & icacls.exe ([IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))) /grant '*S-1-5-32-545:(OI)(CI)RX' /Q | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "the checkout could not be opened to the pupil ($LASTEXITCODE)" }
    if ($NoNetwork) {
        $sid = (Get-LocalUser -Name $UserName).SID.Value
        New-NetFirewallRule -DisplayName $Rule -Direction Outbound -Action Block -Profile Any -LocalUser "D:(A;;CC;;;$sid)" -ErrorAction Stop | Out-Null
        $try = Start-AsPupil $who (Join-Path $env:SystemRoot 'System32\curl.exe') @('-sS', '-m', '20', '-o', 'NUL', 'https://github.com') "$Log.network"
        if (-not $try.WaitForExit(60000) -or $try.ExitCode -eq 0) { Say 'the account still reaches the network'; exit 127 }
        Say "the account has no network (curl ended with $($try.ExitCode))"
    }
    # Its variables come from the account's own profile; what is added goes through a batch file, which holds plain ASCII alone.
    $start = "$Log.cmd"
    $lines = @('@echo off') + @($Environment | ForEach-Object { 'set "{0}"' -f $_ })
    $lines += ((@($Program) + $Arguments | ForEach-Object { '"' + $_ + '"' }) -join ' ')
    $lines += 'exit /b %ERRORLEVEL%'
    if (($lines -join '') -match '[^\x20-\x7E]') { throw 'an argument is not plain ASCII' }
    [IO.File]::WriteAllLines($start, [string[]]$lines, (New-Object System.Text.ASCIIEncoding))
    $begun = Get-Date
    $process = Start-AsPupil $who (Join-Path $env:SystemRoot 'System32\cmd.exe') @('/d', '/c', $start) $Log
    if ($process.WaitForExit($TimeoutSeconds * 1000)) {
        $code = $process.ExitCode
        Say ("{0} ended with {1} after {2} s" -f (Split-Path -Leaf $Program), $code, [math]::Round(((Get-Date) - $begun).TotalSeconds, 1))
    } else {
        & taskkill.exe /T /F /PID $process.Id | Out-Null
        Say "it passed its bound of $TimeoutSeconds s and was ended"
        $code = 124
    }
} catch {
    Say "failed: $($_.Exception.Message)"
} finally {
    if ($NoNetwork) { Remove-NetFirewallRule -DisplayName $Rule -ErrorAction SilentlyContinue }
    foreach ($file in @($Log, "$Log.err")) {
        if (Test-Path -LiteralPath $file) { Get-Content -LiteralPath $file -Encoding UTF8 | ForEach-Object { Write-Host $_ } }
    }
    if (-not $Keep) { Remove-Pupil }
}
exit $code
