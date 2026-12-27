$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$codexExe = Join-Path $projectRoot ".venv\Lib\site-packages\codex_cli_bin\bin\codex.exe"

if (-not (Test-Path -LiteralPath $codexExe -PathType Leaf)) {
    Write-Host "Hoolo Codex çalışma zamanı bulunamadı." -ForegroundColor Red
    Write-Host 'Önce .\.venv\Scripts\python.exe -m pip install -e ".\backend[codex]" çalıştırın.'
    Read-Host "Kapatmak için Enter"
    exit 1
}

Write-Host "Hoolo Codex - ChatGPT girişi" -ForegroundColor Cyan
Write-Host "Bu akış API anahtarı istemez. Tarayıcıda gösterilen adresi açıp cihaz kodunu girin."
Write-Host ""

& $codexExe -c 'service_tier="flex"' login --device-auth
$exitCode = $LASTEXITCODE

if ($exitCode -eq 0) {
    Write-Host "" 
    Write-Host "ChatGPT oturumu başarıyla bağlandı." -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "ChatGPT girişi tamamlanamadı. Çıkış kodu: $exitCode" -ForegroundColor Red
}

Read-Host "Bu pencereyi kapatmak için Enter"
exit $exitCode
