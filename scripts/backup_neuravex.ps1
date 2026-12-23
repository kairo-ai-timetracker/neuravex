# Back-up van Neuravex op de laptop. Draait bij elke aanmelding (Windows-taak
# "Neuravex back-up"), en mag ook met de hand.
#  1. Haalt de code en het leerdagboek op van GitHub (git pull).
#  2. Downloadt een kopie van alles wat de bot geleerd heeft (/api/export) naar
#     ..\backups\neuravex-JJJJ-MM-DD.json, buiten de git-map.
# Het exportwachtwoord staat in ..\backups\export_token.txt (niet in git).
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
$backups = Join-Path (Split-Path -Parent $repo) "backups"
New-Item -ItemType Directory -Force $backups | Out-Null
$log = Join-Path $backups "backup.log"
function Write-Log($text) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $text" | Add-Content -Encoding utf8 $log }

# De laptop is net aangemeld: even wachten op internet.
for ($i = 0; $i -lt 30; $i++) {
    if (Test-Connection -ComputerName github.com -Count 1 -Quiet) { break }
    Start-Sleep -Seconds 10
}

$pull = & git -C $repo pull --ff-only 2>&1
Write-Log "git pull: $($pull -join ' ')"

$tokenFile = Join-Path $backups "export_token.txt"
if (-not (Test-Path $tokenFile)) {
    Write-Log "geen export_token.txt: gegevens niet gedownload"
    exit 0
}
$token = (Get-Content $tokenFile -Raw).Trim()
$target = Join-Path $backups ("neuravex-" + (Get-Date -Format "yyyy-MM-dd") + ".json")
try {
    Invoke-WebRequest -Uri "https://neuravex-production.up.railway.app/api/export" `
        -Headers @{ "X-Export-Token" = $token } -OutFile $target -UseBasicParsing -TimeoutSec 120
    Write-Log "gegevens opgeslagen: $target ($([math]::Round((Get-Item $target).Length / 1KB)) KB)"
} catch {
    Write-Log "download mislukt: $($_.Exception.Message)"
}
