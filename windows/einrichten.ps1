# Richtet Wado als Dauerserver auf einem Windows-Rechner ein. Start: Doppelklick auf einrichten.bat
# Mehrmals ausführen schadet nicht. Mit -OhneYolo entfällt die Kleidungserkennung (spart rund 1 GB).
param([switch]$OhneYolo)

$ErrorActionPreference = 'Stop'
$Port = 8420
$Task = 'Wado'
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root '.venv\Scripts\python.exe'
Set-Location $Root

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Ask($text) { (Read-Host "$text [J/n]") -notmatch '^[nN]' }
# Programme melden Fehler über ihren Rückgabewert, nicht als PowerShell-Fehler
function Run($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "'$exe $arguments' ist fehlgeschlagen (Code $LASTEXITCODE)." }
}
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

try {
    # Autostart ohne Anmeldung und Tailscale-Dauerbetrieb brauchen Administratorrechte
    $me = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        $again = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
        if ($OhneYolo) { $again += ' -OhneYolo' }
        Start-Process powershell.exe -Verb RunAs -ArgumentList $again
        exit
    }

    Step 'Python'
    if (-not (Test-Path $Venv)) {
        $find = {
            foreach ($v in '3.13', '3.12', '3.11') {
                if (Get-Command py.exe -ErrorAction SilentlyContinue) {
                    $ErrorActionPreference = 'Continue'
                    $path = & py.exe "-$v" -c 'import sys; print(sys.executable)' 2>$null
                    if ($LASTEXITCODE -eq 0 -and $path) { return "$path".Trim() }
                }
            }
        }
        $python = & $find
        if (-not $python) {
            if (-not (Ask 'Python fehlt. Jetzt Python 3.13 installieren?')) { throw 'Ohne Python geht es nicht.' }
            Run 'winget' @('install', '--exact', '--id', 'Python.Python.3.13', '--accept-source-agreements', '--accept-package-agreements')
            Refresh-Path
            $python = & $find
            if (-not $python) { throw 'Python ist installiert, aber noch nicht auffindbar. Starte den Rechner neu und führe einrichten.bat noch mal aus.' }
        }
        Run $python @('-m', 'venv', (Join-Path $Root '.venv'))
    }

    Step 'Wado und Pakete (beim ersten Mal einige Minuten)'
    if (Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName $Task }
    Run $Venv @('-m', 'pip', 'install', '-q', '-r', 'requirements.txt')
    $setup = @('start.py', '--setup')
    if (-not $OhneYolo) { $setup += '--yolo' }
    Run $Venv $setup

    Step 'Autostart'
    # S4U: läuft nach jedem Neustart unter deinem Konto, auch wenn sich niemand anmeldet. Ein Windows-Passwort wird nicht gespeichert.
    $action = New-ScheduledTaskAction -Execute $Venv -Argument "start.py --server --port $Port --log data\server.log" -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId $me.Name -LogonType S4U -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName $Task -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Start-ScheduledTask -TaskName $Task
    $up = $false
    foreach ($n in 1..60) {
        try { Invoke-RestMethod "http://localhost:$Port/api/session" -TimeoutSec 2 | Out-Null; $up = $true; break } catch { Start-Sleep 1 }
    }
    if (-not $up) { throw "Wado startet nicht. Der Grund steht in $Root\data\server.log" }
    Write-Host 'Wado läuft.'

    Step 'Energie'
    if (Ask 'Soll der Rechner am Strom nie in den Ruhezustand gehen? Sonst ist Wado dann nicht erreichbar.') {
        Run 'powercfg' @('/change', 'standby-timeout-ac', '0')
        Run 'powercfg' @('/change', 'hibernate-timeout-ac', '0')
    }

    Step 'Tailscale'
    $ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (-not (Test-Path $ts)) {
        if (Ask 'Tailscale fehlt. Jetzt installieren?') {
            Run 'winget' @('install', '--exact', '--id', 'Tailscale.Tailscale', '--accept-source-agreements', '--accept-package-agreements')
        }
    }
    $address = ''
    if (Test-Path $ts) {
        if ((& $ts status --json | Out-String | ConvertFrom-Json).BackendState -ne 'Running') {
            Write-Host 'Falls sich ein Browser öffnet: dort bei Tailscale anmelden.'
            Run $ts @('up', '--unattended')
        }
        # Bleibt auch verbunden, wenn niemand angemeldet ist
        Run $ts @('set', '--unattended=true')
        Write-Host 'Zeigt Tailscale gleich einen Link, öffne ihn und erlaube HTTPS. Nur "Serve", nicht "Funnel".'
        Run $ts @('serve', '--bg', "$Port")
        $address = 'https://' + ((& $ts status --json | Out-String | ConvertFrom-Json).Self.DNSName).TrimEnd('.')
    }

    Step 'Fertig'
    if ($address) { Write-Host "Adresse für alle deine Geräte:  $address" -ForegroundColor Green }
    else { Write-Host 'Ohne Tailscale ist Wado nur auf diesem Rechner erreichbar. Installiere es und führe einrichten.bat noch mal aus.' -ForegroundColor Yellow }
    Write-Host "Auf diesem Rechner:             http://localhost:$Port"
    Write-Host "Passwort:                       $((Get-Content (Join-Path $Root 'data\password.txt') -Raw).Trim())"
    if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
        Write-Host "`nFür Shop-Bilder fehlt Claude Code. In PowerShell: irm https://claude.ai/install.ps1 | iex   Danach einmal 'claude' starten und anmelden."
    }
}
catch {
    Write-Host "`nAbgebrochen: $($_.Exception.Message)" -ForegroundColor Red
}
Read-Host "`nEnter schließt das Fenster"
