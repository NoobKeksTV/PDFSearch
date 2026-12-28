$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python -m pip install --upgrade PyMuPDF pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name PDFSuche `
    --icon PDFSuche.ico `
    --exclude-module tkinter.test `
    PDFSuche.py

Write-Host ""
Write-Host "Fertig: dist\PDFSuche.exe"
