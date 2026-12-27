# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Signs every program of a folder, or one file (spec C, C7-01). The certificate is nobody's here: EDUBOTICS_SIGN_CMD is the whole
# command, up to the files, which are put behind it; the timestamp (RFC 3161) is part of it:
#
#   signtool.exe sign /fd SHA256 /tr http://timestamp.acs.microsoft.com /td SHA256 <whose certificate>
#
# What carries a valid signature of its publisher keeps it (Microsoft's runtime and loader, Eclipse's Java): a school's rule for a
# publisher then still names the one who made the file. Afterwards every one of them has to verify, or this fails.
#
#   sign.ps1 -Folder <folder>  |  sign.ps1 -File <file>
#
# Windows PowerShell 5.1. Exit codes: 0 signed; 1 refused or failed (the reason is printed).

[CmdletBinding()]
param([string]$Folder = '', [string]$File = '')

$ErrorActionPreference = 'Continue'
Set-StrictMode -Version 2.0

function Say([string]$text) { Write-Host ("[sign] " + $text) }

function Get-Unsigned([object[]]$Files) {
    return @($Files | Where-Object { (Get-AuthenticodeSignature -LiteralPath $_.FullName).Status -ne 'Valid' })
}

try {
    if (-not $env:EDUBOTICS_SIGN_CMD) { throw 'EDUBOTICS_SIGN_CMD is not set' }
    if ([bool]$Folder -eq [bool]$File) { throw 'either -Folder or -File' }
    # @() around the whole: PowerShell makes of a list of one that one, and of an empty one nothing.
    $all = @(if ($File) { Get-Item -LiteralPath $File } else { Get-ChildItem -Recurse -File -Force -LiteralPath $Folder | Where-Object { @('.exe', '.dll', '.pyd') -contains $_.Extension } })
    $mine = @(if ($File) { $all } else { Get-Unsigned $all })
    for ($i = 0; $i -lt $mine.Count; $i += 25) {                 # cmd takes 8191 characters
        $names = ($mine[$i..([math]::Min($i + 24, $mine.Count - 1))] | ForEach-Object { '"' + $_.FullName + '"' }) -join ' '
        # Not „& cmd.exe“: Windows PowerShell puts quotes of its own around a word with quotes in it. /s takes away the first and the last.
        $how = New-Object System.Diagnostics.ProcessStartInfo 'cmd.exe', "/d /s /c `"$($env:EDUBOTICS_SIGN_CMD) $names`""
        $how.UseShellExecute = $false
        $done = [System.Diagnostics.Process]::Start($how)
        $done.WaitForExit()
        if ($done.ExitCode -ne 0) { throw "the command ended with $($done.ExitCode)" }
    }
    if (-not $File) {
        $left = @(Get-Unsigned $all)
        if ($left.Count -gt 0) { throw "$($left.Count) programs are not validly signed, the first is $($left[0].FullName)" }
    }
    Say "$($mine.Count) of $($all.Count) programs signed, the others have their publisher's signature"
} catch {
    Say "refused: $($_.Exception.Message)"
    exit 1
}
exit 0
