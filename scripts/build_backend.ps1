# Builds the Python service into build\sidecar\hoolo-backend and starts it once to see that it works.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$output = Join-Path $root 'build\sidecar'
$executable = Join-Path $output 'hoolo-backend\hoolo-backend.exe'

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Python environment missing. Run start-hoolo.bat once.' }

# Other programs bring their own, changed copies of Python; those must not end up in a release.
$base = & $python -c 'import sys; print(sys.base_prefix)'
$signature = Get-AuthenticodeSignature -LiteralPath (Join-Path $base 'python.exe')
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
    throw "This environment does not use the official Python from python.org: $base"
}

& $python -m PyInstaller --noconfirm --clean --log-level ERROR --distpath $output --workpath (Join-Path $root 'build\pyinstaller') (Join-Path $root 'packaging\hoolo_backend.spec')
if ($LASTEXITCODE -ne 0) { throw "The service could not be built (exit code $LASTEXITCODE)." }
& $python (Join-Path $PSScriptRoot 'collect_licenses.py')
if ($LASTEXITCODE -ne 0) { throw 'The licence list could not be written.' }

# The check uses its own folder, port and vault names, so real data is never touched.
$folder = Join-Path ([IO.Path]::GetTempPath()) "hoolo-build-$([guid]::NewGuid().ToString('N'))"
$settings = @{
    HOOLO_DATA_DIR = "$folder\data"; HOOLO_LOG_DIR = "$folder\logs"; HOOLO_RESOURCE_DIR = $root; HOOLO_PORT = '8659'
    HOOLO_CREDENTIAL_PREFIX = 'Hoolo-Build/'; HOOLO_WEBSOCKET_TOKEN = [guid]::NewGuid().ToString('N'); HOOLO_INSTANCE_ID = [guid]::NewGuid().ToString('N')
}
$before = @{}
foreach ($name in $settings.Keys) {
    $before[$name] = [Environment]::GetEnvironmentVariable($name)
    [Environment]::SetEnvironmentVariable($name, $settings[$name])
}
New-Item -ItemType Directory -Path "$folder\data", "$folder\logs" | Out-Null
$errors = Join-Path $folder 'errors.txt'
$service = Start-Process -FilePath $executable -PassThru -WindowStyle Hidden -RedirectStandardError $errors
try {
    $ready = $false
    for ($attempt = 0; $attempt -lt 80 -and -not $ready -and -not $service.HasExited; $attempt++) {
        Start-Sleep -Milliseconds 500
        try { $ready = (Invoke-RestMethod 'http://127.0.0.1:8659/health' -TimeoutSec 2).instance_id -eq $settings.HOOLO_INSTANCE_ID } catch { $ready = $false }
    }
    if (-not $ready) { throw "The built service does not start:`n$(Get-Content -LiteralPath $errors -Tail 15 | Out-String)" }
    Invoke-RestMethod 'http://127.0.0.1:8659/shutdown' -Method Post -Headers @{ Authorization = "Bearer $($settings.HOOLO_WEBSOCKET_TOKEN)" } | Out-Null
    if (-not $service.WaitForExit(15000)) { throw 'The built service does not stop.' }
} finally {
    if (-not $service.HasExited) { $service.Kill(); $service.WaitForExit(5000) | Out-Null }
    foreach ($name in $before.Keys) { [Environment]::SetEnvironmentVariable($name, $before[$name]) }
    Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Output $executable
