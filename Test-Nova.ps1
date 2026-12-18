[CmdletBinding()]
param([ValidateRange(1024, 65535)][int]$Port = 8765)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$DataFile = if ($env:NOVA_DB_PATH) { $env:NOVA_DB_PATH } else { Join-Path $env:LOCALAPPDATA 'Nova\phase1-demo.sqlite3' }
if (Test-Path -LiteralPath $Python) { & $Python --version } else { Write-Host 'Python environment missing. Run Setup-Nova.ps1.' }
if (Get-Command node.exe -ErrorAction SilentlyContinue) { & node.exe --version } else { Write-Host 'Node.js missing.' }
Write-Host "Frontend build exists $(Test-Path -LiteralPath 'frontend\dist\index.html')"
Write-Host "Database $DataFile"
Write-Host "Database exists $(Test-Path -LiteralPath $DataFile)"
$BackupDir = Join-Path (Split-Path -Parent $DataFile) 'backups'
$Backups = @(Get-ChildItem -LiteralPath $BackupDir -Directory -Filter 'nova-backup-*' -ErrorAction SilentlyContinue | Sort-Object Name)
Write-Host "Backups folder $BackupDir"
Write-Host "Backups found $($Backups.Count)$(if ($Backups.Count) { ", latest $($Backups[-1].Name)" })"
$DocumentsDir = Join-Path (Split-Path -Parent $DataFile) "$([IO.Path]::GetFileNameWithoutExtension($DataFile))-documents"
Write-Host "Documents folder $DocumentsDir (exists $(Test-Path -LiteralPath $DocumentsDir))"
$WordInstalled = Test-Path -LiteralPath 'Registry::HKEY_CLASSES_ROOT\Word.Application\CurVer'
Write-Host "Word page checks $(if ($env:NOVA_WORD_CHECK -eq '0') { 'turned off by NOVA_WORD_CHECK' } elseif ($WordInstalled) { 'available' } else { 'unavailable - manual page confirmation' })"
Write-Host "OpenAI drafting $(if ($env:NOVA_ENABLE_OPENAI_DRAFTING -eq '1') { 'enabled for this session' } else { 'off' })"
foreach ($TaskName in 'Nova Discovery', 'Nova Backup') {
    $Task = Get-ScheduledTask -TaskPath '\Nova\' -TaskName $TaskName -ErrorAction SilentlyContinue
    Write-Host "$TaskName task $(if ($Task) { $Task.State } else { 'not registered (opt in with Register-NovaTasks.ps1)' })"
}
$RunnerLog = Join-Path (Split-Path -Parent $DataFile) 'nova-runner.log'
if (Test-Path -LiteralPath $RunnerLog) { Write-Host "Last runner entry $(Get-Content -LiteralPath $RunnerLog -Tail 1)" }
Write-Host "OpenAI key for paid search $(if ($env:OPENAI_API_KEY) { 'present in this session' } else { 'absent - web search stays paused' })"
$TheirStackKey = if ($env:THEIRSTACK_API_KEY) { $true } else { [bool][Environment]::GetEnvironmentVariable('THEIRSTACK_API_KEY', 'User') }
Write-Host "TheirStack key $(if ($TheirStackKey) { 'configured' } else { 'not configured' })"
if (Test-Path -LiteralPath $Python) {
    # Read-only scan of tracked files, the runner log and backups. Prints file names, never secrets.
    & $Python -m backend.privacy
}
try {
    $Health = Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
    Write-Host "Local service $($Health.app) phase $($Health.phase) mode $($Health.mode)"
    try {
        $Discovery = Invoke-RestMethod "http://127.0.0.1:$Port/api/discovery" -TimeoutSec 2
        Write-Host "Discovery boards $($Discovery.settings.feeds.Count), paid search $($Discovery.settings.paid_search), last run $(if ($Discovery.last_run) { "$($Discovery.last_run.status) $($Discovery.last_run.finished_at)" } else { 'never' })"
    } catch {
        Write-Host 'Discovery status unavailable. Restart Nova to load the current version.'
    }
} catch {
    Write-Host 'Local service is stopped or unavailable. Run Start-Nova.ps1.'
}
