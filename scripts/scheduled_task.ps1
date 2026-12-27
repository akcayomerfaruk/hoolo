param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('upsert', 'delete')]
    [string]$Operation,
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-fA-F0-9-]{36}$')]
    [string]$JobId,
    [string]$RunAtUtc = '',
    [string]$BootstrapPath = '',
    [string]$LauncherPath = ''
)

$ErrorActionPreference = 'Stop'
$taskName = "Hoolo-Job-$JobId"

if ($Operation -eq 'delete') {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    exit 0
}

if (-not (Test-Path -LiteralPath $BootstrapPath -PathType Leaf)) {
    throw "Hoolo zamanlanmış görev başlatıcısı bulunamadı."
}

$runAt = [DateTimeOffset]::Parse($RunAtUtc).LocalDateTime
if ($runAt -le (Get-Date)) {
    $runAt = (Get-Date).AddSeconds(2)
}

$escapedBootstrap = $BootstrapPath.Replace('"', '""')
$escapedLauncher = $LauncherPath.Replace('"', '""')
$actionArguments = "-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$escapedBootstrap`" -JobId `"$JobId`" -LauncherPath `"$escapedLauncher`""
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $actionArguments
$trigger = New-ScheduledTaskTrigger -Once -At $runAt
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

Register-ScheduledTask `
    -TaskName $taskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description 'Hoolo kalıcı alarm veya hatırlatıcı başlatıcısı' `
    -Force | Out-Null
