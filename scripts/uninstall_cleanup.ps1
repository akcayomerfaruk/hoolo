param(
    [ValidateSet('Hoolo-Job-', 'Hoolo-CleanupTest-')]
    [string]$TaskPrefix = 'Hoolo-Job-',
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$uuidPattern = '[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}'
$ownedTaskPattern = '^' + [regex]::Escape($TaskPrefix) + $uuidPattern + '$'
$ownedTasks = @(
    Get-ScheduledTask -ErrorAction SilentlyContinue |
        Where-Object { $_.TaskName -match $ownedTaskPattern }
)

if (-not $DryRun) {
    foreach ($task in $ownedTasks) {
        Unregister-ScheduledTask -TaskName $task.TaskName -TaskPath $task.TaskPath -Confirm:$false -ErrorAction Stop
    }

    if ($TaskPrefix -eq 'Hoolo-Job-') {
        Remove-ItemProperty `
            -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' `
            -Name 'Hoolo' `
            -ErrorAction SilentlyContinue
    }
}

[pscustomobject]@{
    task_prefix = $TaskPrefix
    matched = $ownedTasks.Count
    removed = if ($DryRun) { 0 } else { $ownedTasks.Count }
    dry_run = [bool]$DryRun
} | ConvertTo-Json -Compress
