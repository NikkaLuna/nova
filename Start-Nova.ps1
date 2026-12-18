[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python) -or -not (Test-Path -LiteralPath 'frontend\dist\index.html')) {
    throw 'Run Setup-Nova.ps1 first.'
}

$Address = "http://127.0.0.1:$Port"
$Existing = $null
try {
    $Existing = Invoke-RestMethod "$Address/api/health" -TimeoutSec 1
} catch {
    # A stopped Nova will have no health endpoint yet.
}
if ($Existing.app -eq 'Nova') {
    if ($Existing.phase -ne 5) { throw 'Stop the earlier Nova session with Ctrl+C, then start Nova again.' }
    if (-not $NoBrowser) { Start-Process $Address }
    Write-Host "Nova is already running at $Address."
    return
}

# The background helper only opens the browser after the local server responds.
# Run Nova in the foreground so errors are visible and Ctrl+C stops it.
$Opener = $null
try {
    if (-not $NoBrowser) {
        $Opener = Start-Job -ArgumentList $Address -ScriptBlock {
            param($LocalAddress)
            for ($Attempt = 0; $Attempt -lt 30; $Attempt++) {
                try {
                    $Health = Invoke-RestMethod "$LocalAddress/api/health" -TimeoutSec 1
                    if ($Health.app -eq 'Nova' -and $Health.phase -eq 5) {
                        Start-Process $LocalAddress
                        return
                    }
                } catch {}
                Start-Sleep -Milliseconds 350
            }
        }
    }
    Write-Host "Nova URL $Address. Press Ctrl+C to stop."
    & $Python -m uvicorn backend.main:app --host 127.0.0.1 --port $Port --no-access-log
    if ($LASTEXITCODE -ne 0) {
        throw "Nova stopped with exit code $LASTEXITCODE. If the port is busy, try -Port 8766."
    }
} finally {
    if ($Opener) { Remove-Job -Job $Opener -Force }
}
