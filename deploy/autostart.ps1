<#
Starts WakeGate at boot, without a logged-on user and without storing a password.
Run elevated:
  powershell -ExecutionPolicy Bypass -File deploy\autostart.ps1
  powershell -ExecutionPolicy Bypass -File deploy\autostart.ps1 -Remove
#>
#Requires -RunAsAdministrator
param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$task = 'WakeGate'
$root = Split-Path -Parent $PSScriptRoot
$program = Join-Path $root 'wakegate.exe'
$prefix = @()
if (-not (Test-Path -LiteralPath $program)) {
    $program = Join-Path $root '.venv\Scripts\python.exe'
    $prefix = @('-m', 'wakegate')
}

if (-not $Remove) {
    & $program @prefix --check --home $root
    if ($LASTEXITCODE -ne 0) { exit 1 }
}

if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $task
    Unregister-ScheduledTask -TaskName $task -Confirm:$false
}
if ($Remove) { Write-Output 'removed'; return }

$action = @{
    Execute          = $program
    Argument         = ($prefix + '--home', "`"$root`"") -join ' '
    WorkingDirectory = $root
}

$settings = @{
    ExecutionTimeLimit         = [TimeSpan]::Zero
    MultipleInstances          = 'IgnoreNew'
    AllowStartIfOnBatteries    = $true
    DontStopIfGoingOnBatteries = $true
}
$registration = @{
    TaskName  = $task
    Action    = New-ScheduledTaskAction @action
    # Task Scheduler does not treat a non-zero exit code as a failure, so its restart option is not enough.
    # The repeating trigger revives a dead process and is ignored while one is running.
    Trigger   = @(
        New-ScheduledTaskTrigger -AtStartup
        New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
    )
    Principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Limited
    Settings  = New-ScheduledTaskSettingsSet @settings
}
Register-ScheduledTask @registration | Out-Null
Start-ScheduledTask -TaskName $task
Write-Output "started, log: $(Join-Path $root 'logs\wakegate.log')"
