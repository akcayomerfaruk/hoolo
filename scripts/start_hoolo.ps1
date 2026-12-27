# Starts Hoolo from the source code: prepares what is missing, then opens the window.
param([switch]$Production)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root 'frontend'
$python = Join-Path $root '.venv\Scripts\python.exe'

function Assert-Success([string]$Message) {
    if ($LASTEXITCODE -ne 0) { throw "$Message (kod $LASTEXITCODE)" }
}

function Find-Python {
    foreach ($candidate in @(@("py.exe", "-3.13"), @("py.exe", "-3.12"), @("python.exe"))) {
        $command = Get-Command $candidate[0] -ErrorAction SilentlyContinue
        if (-not $command) { continue }
        $arguments = @($candidate | Select-Object -Skip 1)
        try {
            & $command.Source @arguments -c 'import sys; raise SystemExit(sys.version_info < (3, 12))' 2>$null
            if ($LASTEXITCODE -eq 0) { return @{ Path = $command.Source; Arguments = $arguments } }
        } catch {
            continue
        }
    }
    throw 'Python 3.12 veya daha yenisi bulunamadı. https://www.python.org/downloads/ adresinden kurabilirsin.'
}

try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        Write-Host 'Python ortamı hazırlanıyor (yalnızca ilk seferde)...'
        $found = Find-Python
        $arguments = $found.Arguments
        & $found.Path @arguments -m venv (Join-Path $root '.venv')
        Assert-Success 'Python ortamı oluşturulamadı.'
        & $python -m pip install --quiet -e "$(Join-Path $root 'backend')[all]"
        Assert-Success 'Python paketleri kurulamadı.'
    }

    if (-not (Get-Command 'npm.cmd' -ErrorAction SilentlyContinue)) {
        throw 'Node.js bulunamadı. https://nodejs.org adresinden LTS sürümünü kurabilirsin.'
    }
    Push-Location $frontend
    try {
        if (-not (Test-Path -LiteralPath 'node_modules' -PathType Container)) {
            Write-Host 'Arayüz paketleri kuruluyor (yalnızca ilk seferde)...'
            & npm.cmd ci
            Assert-Success 'Arayüz paketleri kurulamadı.'
        }
        Write-Host 'Hoolo açılıyor. Bu pencereyi Hoolo açıkken kapatma.'
        & npm.cmd run $(if ($Production) { 'electron:production-local' } else { 'electron:dev' })
        Assert-Success 'Hoolo beklenmedik biçimde kapandı.'
    } finally {
        Pop-Location
    }
} catch {
    Write-Host "Hoolo başlatılamadı: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
