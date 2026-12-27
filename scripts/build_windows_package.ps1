# Builds Hoolo for Windows into the release folder.
param(
    [ValidateSet('Dir', 'Installer')]
    [string]$Target = 'Installer',
    [switch]$SkipBackend
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root 'frontend'
$builder = Join-Path $frontend 'node_modules\.bin\electron-builder.cmd'

if (-not (Test-Path -LiteralPath $builder -PathType Leaf)) { throw 'Interface packages missing. Run "npm ci" in the frontend folder.' }
if (-not $SkipBackend) { & (Join-Path $PSScriptRoot 'build_backend.ps1') | Write-Output }

Push-Location $frontend
try {
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'The interface could not be built.' }
    # Nothing is ever published from here.
    if ($Target -eq 'Installer') { & $builder --win nsis portable --publish never }
    else { & $builder --win --dir --publish never }
    if ($LASTEXITCODE -ne 0) { throw 'The Windows package could not be built.' }
} finally {
    Pop-Location
}
Write-Output (Join-Path $root 'release')
