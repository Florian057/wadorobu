# Holt die neueste Version von GitHub und startet Wado neu. Start: Doppelklick auf aktualisieren.bat
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root '.venv\Scripts\python.exe'
Set-Location $Root

function Run($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "'$exe $arguments' ist fehlgeschlagen (Code $LASTEXITCODE)." }
}

try {
    $me = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
        exit
    }
    if (Test-Path '.git') { Run 'git' @('pull', '--ff-only') }
    else { Write-Host 'Kein Git-Ordner: Ich starte nur neu. Neue Dateien vorher von Hand hierher kopieren, "data" und "models" behalten.' }
    Stop-ScheduledTask -TaskName 'Wado'
    Run $Venv @('-m', 'pip', 'install', '-q', '-r', 'requirements.txt')
    Start-ScheduledTask -TaskName 'Wado'
    Write-Host 'Wado ist aktuell und startet neu.' -ForegroundColor Green
}
catch {
    Write-Host "Abgebrochen: $($_.Exception.Message)" -ForegroundColor Red
    Start-ScheduledTask -TaskName 'Wado' -ErrorAction SilentlyContinue
}
Read-Host 'Enter schließt das Fenster'
