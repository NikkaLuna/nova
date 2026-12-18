[CmdletBinding()]
param(
    [ValidateSet('Status', 'Register', 'Unregister')][string]$Action = 'Status',
    [switch]$Approve
)

# Opt-in Windows scheduling for Nova. Nothing is registered unless you run -Action Register and confirm.
#   Nova Discovery : 8:30 AM and 4:30 PM daily, plus hourly 7 AM-10 PM. Nova decides what is due: active mode runs
#                    both main runs and the free checks set in Settings; passive mode runs Mondays at 8:30.
#                    A missed main run catches up once when the PC is available. TheirStack credits follow Settings.
#   Nova Backup    : 6:30 PM daily verified backup, keeping 7 daily, 4 weekly and 12 monthly scheduled copies.
# Tasks run as you, only while you are signed in, with no stored password. The dashboard does not need to be open.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Folder = '\Nova\'
$Names = @('Nova Discovery', 'Nova Backup')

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
    Write-Warning 'This PC is not on Central time. Tasks start at local 8:30, 4:30 and 6:30; Nova still runs only the Central slot that is due.'
}
if (-not $Approve) {
    Write-Host 'This registers two Windows scheduled tasks for your account: Nova Discovery (8:30 AM and 4:30 PM)'
    Write-Host 'and Nova Backup (6:30 PM). Paid web search runs only if you turned it on in Settings > Discovery.'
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
# Hourly wake-ups from 7 AM to 10 PM for the free checks chosen in Settings. Nova skips any that are not due.
$Hourly = New-ScheduledTaskTrigger -Daily -At '7:00AM'
$Hourly.Repetition = (New-ScheduledTaskTrigger -Once -At '7:00AM' -RepetitionInterval (New-TimeSpan -Hours 1) `
    -RepetitionDuration (New-TimeSpan -Hours 15)).Repetition
$Tasks = @{
    'Nova Discovery' = @{
        Arguments = "-m backend.runner$DbArgument discover --scheduled"
        Triggers = @((New-ScheduledTaskTrigger -Daily -At '8:30AM'), (New-ScheduledTaskTrigger -Daily -At '4:30PM'), $Hourly)
    }
    'Nova Backup' = @{
        Arguments = "-m backend.runner$DbArgument backup"
        Triggers = @(New-ScheduledTaskTrigger -Daily -At '6:30PM')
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
