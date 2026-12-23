[CmdletBinding()]
param(
    [ValidateSet('Status', 'Register', 'Unregister')][string]$Action = 'Status',
    [switch]$Approve,
    [switch]$OutlookOnly,
    [switch]$BackupOnly
)

# Opt-in Windows scheduling for Nova. Nothing is registered unless you run -Action Register and confirm.
#   Nova Discovery : checks locally every five minutes. Nova uses the Central-time schedule in Settings.
#                    A missed main run catches up once when the PC is available. TheirStack credits follow Settings.
#   Nova Backup    : 9:00 AM daily verified backup, keeping 30 daily, 4 weekly and 12 monthly scheduled copies.
#                    A backup missed while the PC was off or signed out is made once at the next sign-in.
#                    If OneDrive copies are on (Settings > Backups), each verified backup is then copied to the
#                    Nova account's OneDrive app folder; an hourly repeat retries copies OneDrive missed.
# Tasks run as you, only while you are signed in, with no stored password. The dashboard does not need to be open.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Folder = '\Nova\'
$Names = if ($OutlookOnly) { @('Nova Outlook') } elseif ($BackupOnly) { @('Nova Backup') } elseif ($Action -eq 'Status') {
    @('Nova Discovery', 'Nova Backup', 'Nova Outlook')
} else { @('Nova Discovery', 'Nova Backup') }

function Show-NovaTasks {
    foreach ($Name in $Names) {
        $Task = Get-ScheduledTask -TaskPath $Folder -TaskName $Name -ErrorAction SilentlyContinue
        if ($Task) {
            $Info = Get-ScheduledTaskInfo -TaskPath $Folder -TaskName $Name
            Write-Host "$Name : $($Task.State), last run $($Info.LastRunTime) (result $($Info.LastTaskResult)), next $($Info.NextRunTime)"
        } else {
            Write-Host "$Name : not registered"
        }
    }
    $Log = Join-Path (Split-Path -Parent $DataFile) 'nova-runner.log'
    if (Test-Path -LiteralPath $Log) {
        Write-Host "Recent runner log ($Log):"
        Get-Content -LiteralPath $Log -Tail 5 | ForEach-Object { Write-Host "  $_" }
    }
}

$DataFile = if ($env:NOVA_DB_PATH) { $env:NOVA_DB_PATH } else { Join-Path $env:LOCALAPPDATA 'Nova\phase1-demo.sqlite3' }

if ($Action -eq 'Status') {
    Show-NovaTasks
    Write-Host 'To turn on scheduling run: .\Register-NovaTasks.ps1 -Action Register'
    return
}

if ($Action -eq 'Unregister') {
    foreach ($Name in $Names) {
        if (Get-ScheduledTask -TaskPath $Folder -TaskName $Name -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskPath $Folder -TaskName $Name -Confirm:$false
            Write-Host "Removed $Name."
        }
    }
    Write-Host 'Scheduling is off. Run now and manual backups still work.'
    return
}

$Pythonw = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $Pythonw)) { throw 'Run Setup-Nova.ps1 first.' }
if (-not (Test-Path -LiteralPath $DataFile)) { throw "No Nova database at $DataFile. Start Nova once first." }
if ((Get-TimeZone).Id -ne 'Central Standard Time') {
    Write-Warning 'Discovery and backups use Central time. The backup trigger starts at 9:00 AM in this PC’s time zone.'
}
if (-not $Approve) {
    if ($OutlookOnly) {
        Write-Host 'This registers only Nova Outlook, which uses the dedicated mailbox schedule in Settings.'
    } elseif ($BackupOnly) {
        Write-Host 'This registers only Nova Backup: a verified local backup daily at 9:00 AM. It uses no API credits.'
    } else {
        Write-Host 'This registers Nova Discovery (using your schedule in Settings) and Nova Backup (9:00 AM).'
        Write-Host 'Paid web search runs only if you turned it on in Settings > Discovery.'
    }
    $Answer = Read-Host 'Type REGISTER to continue'
    if ($Answer -cne 'REGISTER') {
        Write-Host 'Cancelled. Nothing was registered.'
        return
    }
}

$DbArgument = if ($env:NOVA_DB_PATH) { " --db `"$env:NOVA_DB_PATH`"" } else { '' }
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
# A local wake-up makes no provider request unless a Central-time slot is due.
$ScheduleCheck = New-ScheduledTaskTrigger -Daily -At '12:00AM'
$ScheduleCheck.Repetition = (New-ScheduledTaskTrigger -Once -At '12:00AM' -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration (New-TimeSpan -Days 1)).Repetition
# The backup trigger repeats hourly after 9:00 AM. A repeat does nothing unless a backup is due or a verified
# backup still waits for its OneDrive copy (for example after the PC was offline), and makes no network call otherwise.
$BackupDaily = New-ScheduledTaskTrigger -Daily -At '9:00AM'
$BackupDaily.Repetition = (New-ScheduledTaskTrigger -Once -At '9:00AM' -RepetitionInterval (New-TimeSpan -Hours 1) `
    -RepetitionDuration (New-TimeSpan -Days 1)).Repetition
$Tasks = @{
    'Nova Outlook' = @{
        Arguments = "-m backend.runner$DbArgument outlook --scheduled"
        Triggers = @($ScheduleCheck)
    }
    'Nova Discovery' = @{
        Arguments = "-m backend.runner$DbArgument discover --scheduled"
        Triggers = @($ScheduleCheck)
    }
    'Nova Backup' = @{
        Arguments = "-m backend.runner$DbArgument backup"
        # Daily at 9:00 AM, and at sign-in so a backup missed while the PC was off is made once. The runner
        # skips the run when a scheduled backup already exists since the latest 9:00 AM Central.
        Triggers = @($BackupDaily, (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"))
    }
}
foreach ($Name in $Names) {
    $Task = $Tasks[$Name]
    $Command = New-ScheduledTaskAction -Execute $Pythonw -Argument $Task.Arguments -WorkingDirectory $PSScriptRoot
    Register-ScheduledTask -TaskPath $Folder -TaskName $Name -Action $Command -Trigger $Task.Triggers `
        -Settings $Settings -Principal $Principal -Description 'Nova career assistant (local). Remove with Register-NovaTasks.ps1 -Action Unregister.' -Force | Out-Null
    Write-Host "Registered $Name."
}
Show-NovaTasks
