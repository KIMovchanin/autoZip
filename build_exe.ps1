$ErrorActionPreference = "Stop"

$pyinstaller = Join-Path $PSScriptRoot ".venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $pyinstaller)) {
    throw "PyInstaller not found at $pyinstaller. Install dependencies with pip install -r requirements-dev.txt"
}

Push-Location $PSScriptRoot
try {
    & $pyinstaller `
        --noconfirm `
        --clean `
        --onefile `
        --windowed `
        --name autoZip `
        --icon autozip_icon.ico `
        --add-data "autozip_icon.ico;." `
        main.py
    Write-Host "`nBuild completed: $(Join-Path $PSScriptRoot 'dist\autoZip.exe')" -ForegroundColor Green
}
finally {
    Pop-Location
}
