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
    $LensLabExe = Join-Path $LensLabRoot 'dist\LensLab\LensLab.exe'
    $LensLabBundle = Split-Path -Parent $LensLabExe
    foreach ($RequiredFile in @('LensLab.exe','_internal\docs\PROTOCOLS.md','_internal\licenses\inventory.json','_internal\pyqtgraph\colors\maps\viridis.csv')) {
        if (-not (Test-Path -LiteralPath (Join-Path $LensLabBundle $RequiredFile))) {
            throw "Package missing $RequiredFile"
        }
    }
    $LensLabVersion = & $LensLabPython -c 'import lenslab; print(lenslab.__version__)'
    $LensLabArchive = Join-Path $LensLabRoot "dist\LensLab-$LensLabVersion-windows-x64.zip"
    if (Test-Path -LiteralPath $LensLabArchive) {
        $LensLabArchive = Join-Path $LensLabRoot "dist\LensLab-$LensLabVersion-windows-x64-$(Get-Date -Format yyyyMMdd-HHmmss).zip"
    }
    & $LensLabPython -m zipfile -c $LensLabArchive $LensLabBundle
    if ($LASTEXITCODE -ne 0) { throw 'Archive creation failed.' }
    $Digest = (Get-FileHash -LiteralPath $LensLabArchive -Algorithm SHA256).Hash.ToLowerInvariant()
    "$Digest  $(Split-Path -Leaf $LensLabArchive)" | Set-Content -LiteralPath "$LensLabArchive.sha256" -Encoding ascii
    Write-Output "Portable distribution $LensLabArchive"
} finally {
    Pop-Location
}
