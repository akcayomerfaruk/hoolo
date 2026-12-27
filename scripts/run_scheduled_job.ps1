param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-fA-F0-9-]{36}$')]
    [string]$JobId,
    [string]$LauncherPath = ''
)

$ErrorActionPreference = 'SilentlyContinue'
$healthy = $false
try {
    $response = Invoke-WebRequest -Uri 'http://127.0.0.1:8555/health' -UseBasicParsing -TimeoutSec 2
    $healthy = $response.StatusCode -eq 200
} catch {
    $healthy = $false
}

if ($healthy) {
    exit 0
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$launcher = if ($LauncherPath) { $LauncherPath } else { Join-Path $projectRoot 'start-hoolo.bat' }
if (Test-Path -LiteralPath $launcher -PathType Leaf) {
    Start-Process -FilePath $launcher -WorkingDirectory $projectRoot -WindowStyle Hidden
}
