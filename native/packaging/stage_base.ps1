# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Stages the native app's ONE interpreter base and its site directories (spec C, C4-01), the way
# C7-01's build.ps1 stages the product and the proof workflow's Windows leg stages it for the tests:
#
#   <Destination>\python\         python-build-standalone, exactly native\packaging\python.pin's
#                                 archive: downloaded, refused unless its SHA-256 equals the pin's,
#                                 unpacked with Windows' tar.exe
#   <Destination>\site\           the engine: pip install --require-hashes --only-binary :all:
#                                 --no-deps --target, from requirements-engine.win.lock; then
#                                 icacls /reset /T, so every file inherits the stage's ACL (pip
#                                 moves the packages out of a temporary folder only its owner reads)
#   <Destination>\site-capture\   the capture process (C4-10): the FULL opencv-python and its numpy, from
#                                 requirements-capture.win.lock, the same way
#   <Destination>\site-test\      only with -TestLock: the proof's test tools, the same way
#   <Destination>\python\python313._pth
#                                 Lib, DLLs and ..\site, then the native app's import roots
#                                 (native\packaging\import_roots.py prints them under -SourceRoot, by
#                                 default the checkout holding this script): the interpreter sees the
#                                 standard library, the engine's packages and the app's own, never the
#                                 base's own Lib\site-packages (which holds the pip that staged the
#                                 sites) and nothing the environment names, so `python -I -m
#                                 edubotics_robot` resolves. The root lines are absolute paths until
#                                 C7-01's build copies the roots into the stage it ships.
#                                 -ProofPath appends the proof's own lines after a comment (the test
#                                 site and the source roots the tests import); a product stage has none.
#   <Destination>\python-capture\ the capture process's interpreter: python.exe with the DLLs that have to lie
#                                 beside it, byte for byte the base's, and a python313._pth of its own that
#                                 names the base's Lib and DLLs, ..\site-capture and what the process leans on
#                                 (import_roots.py --capture-pth-lines). CPython reads the _pth beside
#                                 python313.dll before anything else, so the engine's OpenCV, which has no
#                                 Media Foundation, and its numpy are on no path of this process.
#   <Destination>\stage.json      what was staged: the pin, each lock's SHA-256, the _pth lines.
#
# C4-12 adds its site directory (host) here; C7-01's build.ps1 calls this.
#
#   stage_base.ps1 -Destination <dir> [-TestLock <lock>] [-ProofPath <path>[,<path>...]]
#                  [-Archive <tar.gz>] [-SourceRoot <checkout>]
#
# Windows PowerShell 5.1. Exit codes: 0 staged; 1 refused or failed (the reason is printed).

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Destination,
    [string]$EngineLock = '',
    [string]$CaptureLock = '',
    [string]$TestLock = '',
    [string[]]$ProofPath = @(),
    [string]$Archive = '',
    [string]$SourceRoot = ''
)

$ErrorActionPreference = 'Continue'
# Windows PowerShell 5.1 draws a progress bar per received block, which slows a download tenfold.
$ProgressPreference = 'SilentlyContinue'
Set-StrictMode -Version 2.0

$Packaging = $PSScriptRoot
$PinPath = Join-Path $Packaging 'python.pin'
if (-not $EngineLock) { $EngineLock = Join-Path $Packaging 'requirements-engine.win.lock' }
if (-not $CaptureLock) { $CaptureLock = Join-Path $Packaging 'requirements-capture.win.lock' }
if (-not $SourceRoot) { $SourceRoot = [IO.Path]::GetFullPath((Join-Path $Packaging '..\..')) }
# The product's three lines; the order is the import order.
$ProductPth = @('Lib', 'DLLs', '..\site')
# What the capture process's interpreter needs beside it: python3.dll is what cv2.pyd, an abi3 module, imports.
$CaptureInterpreter = @('python.exe', 'python3.dll', 'python313.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')

function Say([string]$text) { Write-Host ("[stage_base] " + $text) }

function Get-Sha256([string]$Path) {
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

function Write-Utf8NoBom([string]$Path, [string[]]$Lines) {
    # getpath reads python313._pth as UTF-8: a BOM would become part of its first line.
    [IO.File]::WriteAllLines($Path, $Lines, (New-Object System.Text.UTF8Encoding $false))
}

function Read-Pin {
    # Every field the stage acts on is checked against the ONE shape a python-build-standalone
    # release asset has; the archive's bytes are then checked against `sha256`.
    $pin = Get-Content -Raw -LiteralPath $PinPath | ConvertFrom-Json
    if ($pin.schema -cne 'edubotics-python-pin/1') { throw "python.pin: unknown schema '$($pin.schema)'" }
    if ($pin.sha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'python.pin: sha256 is not 64 hex digits' }
    if ($pin.version -cnotmatch '^3\.13\.[0-9]+$' -or $pin.release -cnotmatch '^[0-9]{8}$' -or $pin.archive_root -cne 'python') {
        throw 'python.pin: version, release or archive_root is not a python-build-standalone 3.13 build'
    }
    $expectedFile = 'cpython-{0}+{1}-x86_64-pc-windows-msvc-install_only_stripped.tar.gz' -f $pin.version, $pin.release
    if ($pin.file -cne $expectedFile) { throw "python.pin: file is not $expectedFile" }
    $expectedUrl = 'https://github.com/astral-sh/python-build-standalone/releases/download/{0}/{1}' -f $pin.release, $expectedFile.Replace('+', '%2B')
    if ($pin.url -cne $expectedUrl) { throw 'python.pin: the url is not the python-build-standalone release asset of its release and file' }
    return $pin
}

function Install-Site([string]$Python, [string]$Lock, [string]$Target) {
    if (-not (Test-Path -LiteralPath $Lock -PathType Leaf)) { throw "no lock at $Lock" }
    Say ("{0} -> {1}" -f (Split-Path -Leaf $Lock), $Target)
    # pip's own --isolated: no PIP_* variable and no pip.ini decides anything here.
    & $Python -I -m pip --isolated install --no-input --disable-pip-version-check --no-cache-dir --require-hashes --only-binary ':all:' --no-deps --target $Target -r $Lock
    if ($LASTEXITCODE -ne 0) { throw "pip could not install $Lock ($LASTEXITCODE)" }
    # pip --target installs into tempfile.mkdtemp() (os.mkdir(path, 0o700): on Windows a protected
    # DACL for SYSTEM, Administrators and the owner alone, inherited by all it holds) and then MOVES
    # each package into $Target. A move within one volume keeps an item's ACL, so every other account
    # would see the packages and read none of them (run 49098577330: a standard user found `pytest`
    # only as an empty namespace package). Every item goes back to inheriting the stage's ACL.
    & icacls.exe $Target /reset /T /Q | ForEach-Object { Say "icacls: $_" }
    if ($LASTEXITCODE -ne 0) { throw "icacls could not reset the ACL of $Target ($LASTEXITCODE)" }
}

try {
    $pin = Read-Pin
    $Destination = [IO.Path]::GetFullPath($Destination)
    if ((Test-Path -LiteralPath $Destination) -and @(Get-ChildItem -Force -LiteralPath $Destination).Count -gt 0) {
        throw "$Destination is not empty: a stage is built from nothing"
    }
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null

    if (-not $Archive) {
        $downloads = $Destination + '.download'
        New-Item -ItemType Directory -Force -Path $downloads | Out-Null
        $Archive = Join-Path $downloads $pin.file
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Say "downloading $($pin.implementation) $($pin.version) ($($pin.release))"
        Invoke-WebRequest -UseBasicParsing -Uri $pin.url -OutFile $Archive -ErrorAction Stop
    }
    $hash = Get-Sha256 $Archive
    if ($hash -cne $pin.sha256) { throw "the interpreter archive hashes to $hash, python.pin says $($pin.sha256)" }
    Say "archive verified: sha256 $hash"
    & tar.exe -xzf $Archive -C $Destination
    if ($LASTEXITCODE -ne 0) { throw "tar.exe could not unpack the interpreter ($LASTEXITCODE)" }

    $baseDir = Join-Path $Destination $pin.archive_root
    $python = Join-Path $baseDir 'python.exe'
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "the archive holds no $($pin.archive_root)\python.exe" }
    $pth = Join-Path $baseDir 'python313._pth'
    if (Test-Path -LiteralPath $pth) { throw 'the archive already holds a python313._pth' }
    $version = (& $python -I -c 'import platform; print(platform.python_version())' | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw "the staged python.exe does not start ($LASTEXITCODE)" }
    if ($version -ne $pin.version) { throw "the staged interpreter is $version, python.pin says $($pin.version)" }

    # The sites are filled by the base's own pip BEFORE the _pth exists: afterwards the base's
    # Lib\site-packages, where that pip lives, is no longer on sys.path.
    $sites = [ordered]@{ engine = @{ lock = $EngineLock; dir = (Join-Path $Destination 'site') } }
    $sites['capture'] = @{ lock = $CaptureLock; dir = (Join-Path $Destination 'site-capture') }
    if ($TestLock) { $sites['test'] = @{ lock = $TestLock; dir = (Join-Path $Destination 'site-test') } }
    foreach ($name in $sites.Keys) { Install-Site $python $sites[$name].lock $sites[$name].dir }

    # The import roots, from the ONE list both writers read (make_dev_venv.sh writes them into a .pth).
    $rootLines = @(& $python -I (Join-Path $Packaging 'import_roots.py') --pth-lines $SourceRoot)
    if ($LASTEXITCODE -ne 0 -or $rootLines.Count -eq 0) { throw "import_roots.py refused the import roots under $SourceRoot ($LASTEXITCODE)" }

    $lines = @('# The native app''s interpreter path (native/packaging/stage_base.ps1): the standard library and the engine.') + $ProductPth
    $lines += '# The native app''s import roots (native/packaging/import_roots.py).'
    $lines += $rootLines
    if ($TestLock -or $ProofPath.Count -gt 0) {
        $lines += '# Proof only (stage_base.ps1 -TestLock/-ProofPath): the test tools and the source roots the tests import.'
        if ($TestLock) { $lines += '..\site-test' }
        foreach ($p in $ProofPath) {
            if (-not [IO.Path]::IsPathRooted($p)) { throw "-ProofPath takes absolute paths: $p" }
            $lines += [IO.Path]::GetFullPath($p)
        }
    }
    Write-Utf8NoBom $pth $lines

    $probe = (& $python -I -c 'import os, sys; print(sys.flags.isolated); print(*[os.path.abspath(p) for p in sys.path[:int(sys.argv[1])]], sep=chr(10))' ($ProductPth.Count + $rootLines.Count) | Out-String).Trim() -split "`r?`n"
    if ($LASTEXITCODE -ne 0) { throw "the staged interpreter does not start with its _pth ($LASTEXITCODE)" }
    $expected = @('1') + ($ProductPth | ForEach-Object { [IO.Path]::GetFullPath((Join-Path $baseDir $_)) }) + ($rootLines | ForEach-Object { [IO.Path]::GetFullPath($_) })
    for ($i = 0; $i -lt $expected.Count; $i++) {
        if ($probe.Count -le $i -or $probe[$i] -ne $expected[$i]) {
            throw ("the staged interpreter's sys.path starts {0}, not {1}" -f ($probe -join ' | '), ($expected -join ' | '))
        }
    }

    # The capture process's interpreter, held to its own path the same way.
    $captureRoots = @(& $python -I (Join-Path $Packaging 'import_roots.py') --capture-pth-lines $SourceRoot)
    if ($LASTEXITCODE -ne 0 -or $captureRoots.Count -eq 0) { throw "import_roots.py refused the capture roots under $SourceRoot ($LASTEXITCODE)" }
    $captureDir = Join-Path $Destination 'python-capture'
    New-Item -ItemType Directory -Force -Path $captureDir | Out-Null
    foreach ($name in $CaptureInterpreter) { Copy-Item -LiteralPath (Join-Path $baseDir $name) -Destination $captureDir -ErrorAction Stop }
    $capturePth = @(('..\{0}\Lib' -f $pin.archive_root), ('..\{0}\DLLs' -f $pin.archive_root), '..\site-capture') + $captureRoots
    Write-Utf8NoBom (Join-Path $captureDir 'python313._pth') (@('# The capture process''s interpreter path (native/packaging/stage_base.ps1).') + $capturePth)
    $probe = (& (Join-Path $captureDir 'python.exe') -I -c 'import os, sys; print(sys.flags.isolated); print(*[os.path.abspath(p) for p in sys.path], sep=chr(10))' | Out-String).Trim() -split "`r?`n"
    if ($LASTEXITCODE -ne 0) { throw "the capture process's interpreter does not start ($LASTEXITCODE)" }
    $expected = @('1') + ($capturePth | ForEach-Object { if ([IO.Path]::IsPathRooted($_)) { [IO.Path]::GetFullPath($_) } else { [IO.Path]::GetFullPath((Join-Path $captureDir $_)) } })
    if (($probe -join '|') -ne ($expected -join '|')) { throw ("the capture interpreter's sys.path is {0}, not {1}" -f ($probe -join ' | '), ($expected -join ' | ')) }

    $manifest = [ordered]@{
        schema   = 'edubotics-stage/1'
        python   = [ordered]@{ version = $pin.version; release = $pin.release; file = $pin.file; sha256 = $pin.sha256 }
        sites    = [ordered]@{}
        pth      = $lines
        capture_pth = $capturePth
    }
    foreach ($name in $sites.Keys) {
        $manifest.sites[$name] = [ordered]@{
            dir         = $sites[$name].dir
            lock        = (Split-Path -Leaf $sites[$name].lock)
            lock_sha256 = (Get-Sha256 $sites[$name].lock)
        }
    }
    Write-Utf8NoBom (Join-Path $Destination 'stage.json') @(($manifest | ConvertTo-Json -Depth 5))
    Say "staged $($pin.implementation) $($pin.version) with $($sites.Keys -join ', ') at $Destination"
} catch {
    Say "refused: $($_.Exception.Message)"
    exit 1
}
exit 0
