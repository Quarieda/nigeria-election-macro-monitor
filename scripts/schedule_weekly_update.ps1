<#
Registers (or removes) a Windows Task Scheduler job that runs the data pipeline every week.

  powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1                  # Mondays 08:00
  powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1 -Day Wednesday -Time 07:30
  powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1 -Commit          # also git-commit updates
  powershell -ExecutionPolicy Bypass -File scripts\schedule_weekly_update.ps1 -Remove          # delete the job

The job runs as the current user while logged on, needs a network connection, and catches up at the next
log-on if the computer was off at the scheduled time. Each run writes a log to logs\ and a summary to
data\results\update_report.md.
#>
param(
    [ValidateSet("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")]
    [string]$Day = "Monday",
    [string]$Time = "08:00",
    [switch]$Commit,
    [switch]$Remove
)

$TaskName = "Election Macro Monitor - weekly data update"
$Root = Split-Path -Parent $PSScriptRoot

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output "Removed scheduled task '$TaskName'."
    return
}

$Python = (Get-Command python -ErrorAction Stop).Source
$Arguments = "scripts\run_pipeline.py"
if ($Commit) { $Arguments += " --commit" }

$Action = New-ScheduledTaskAction -Execute $Python -Argument $Arguments -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $Day -At $Time
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -Description "Downloads new CBN releases and rebuilds the Nigeria Election Macro Monitor ($Root)." -Force | Out-Null

Write-Output "Scheduled '$TaskName': every $Day at $Time."
Write-Output "Command: $Python $Arguments  (in $Root)"
Write-Output "Run it now:  Start-ScheduledTask -TaskName '$TaskName'"
