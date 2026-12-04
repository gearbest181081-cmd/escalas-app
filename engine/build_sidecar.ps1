# Empacota o motor Python como sidecar do Tauri (Windows). Rode no PowerShell, na raiz do repositório:
#   .\engine\build_sidecar.ps1
# Requer Python 3.11+ no PATH. Gera app\src-tauri\binaries\motor-x86_64-pc-windows-msvc.exe
$ErrorActionPreference = 'Stop'
$engine = Join-Path $PSScriptRoot '.'
$dest = Join-Path $PSScriptRoot '..\app\src-tauri\binaries'
$triple = (rustc -vV | Select-String '^host:').ToString().Split(' ')[1]
if (-not $triple) { $triple = 'x86_64-pc-windows-msvc' }

Push-Location $engine
try {
    python -m venv .venv-build
    & .\.venv-build\Scripts\python.exe -m pip install --upgrade pip
    & .\.venv-build\Scripts\python.exe -m pip install . pyinstaller
    # entrada: o módulo do CLI; inclui os dados de regras legais e o OR-Tools
    & .\.venv-build\Scripts\pyinstaller.exe --onefile --name motor `
        --collect-all ortools --collect-data escalas `
        --distpath dist-sidecar --workpath build-sidecar --specpath build-sidecar `
        --paths . escalas\cli.py
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item dist-sidecar\motor.exe (Join-Path $dest "motor-$triple.exe") -Force
    Write-Host "Sidecar pronto: $dest\motor-$triple.exe"
    # teste rápido
    '{"schedule":{"start":"2026-12-14","days":1,"cells":[]},"employees":[]}' | & (Join-Path $dest "motor-$triple.exe") validate
} finally {
    Pop-Location
}
