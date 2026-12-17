# Onda 4 - Script Seguro (Dry-Run por padrao) de Separacao de Repositorios (OrbeSystems/IMORTAL vs INHO ERP)
param([switch]$Apply, [string]$TargetInhoDir = "D:\OrbeSystems\inho-erp-standalone")
$ErrorActionPreference = "Stop"

Write-Host "=== ONDA 4: SEPARACAO SEGURA DE REPOSITORIOS (Apply=$Apply) ==="
$srcBackend  = "D:\OrbeSystems\orbe-systems\inho_backend"
$srcFrontend = "D:\OrbeSystems\inho_frontend"
$srcWhatsApp = "D:\OrbeSystems\orbe-systems\whatsapp_bot"

foreach ($p in @($srcBackend, $srcFrontend, $srcWhatsApp)) {
  if (-not (Test-Path $p)) { throw "Diretorio obrigatorio ausente: $p" }
}

if (-not $Apply) {
  Write-Host "[DRY-RUN] Nenhuma pasta nem remote Git foi alterada."
  Write-Host "[DRY-RUN] Use -Apply para montar $TargetInhoDir com inho_backend, inho_frontend e whatsapp_bot."
  exit 0
}

New-Item -ItemType Directory -Force $TargetInhoDir | Out-Null
robocopy $srcBackend  "$TargetInhoDir\inho_backend"  /MIR /XD .venv venv __pycache__ .pytest_cache | Out-Null
robocopy $srcFrontend "$TargetInhoDir\inho_frontend" /MIR /XD .next node_modules test-results .git | Out-Null
robocopy $srcWhatsApp "$TargetInhoDir\whatsapp_bot"  /MIR /XD node_modules auth_info_baileys | Out-Null
Write-Host "Estrutura isolada gerada em $TargetInhoDir pronta para git init e remote privado."
