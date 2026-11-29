$ErrorActionPreference = 'Stop'
$LensLabRoot = Split-Path -Parent $PSScriptRoot
$LensLabPython = Join-Path $LensLabRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $LensLabPython)) {
    throw 'Create .venv and install requirements-dev.txt first.'
}
Push-Location -LiteralPath $LensLabRoot
try {
    & $LensLabPython scripts/create_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed.' }
    & $LensLabPython scripts/collect_licenses.py
    if ($LASTEXITCODE -ne 0) { throw 'License collection failed.' }
    & $LensLabPython -m PyInstaller --noconfirm LensLab.spec
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
} finally {
    Pop-Location
}
