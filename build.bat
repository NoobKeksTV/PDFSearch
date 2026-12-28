@echo off
cd /d "%~dp0"
python -m pip install --upgrade PyMuPDF pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PDFSuche --icon PDFSuche.ico --exclude-module tkinter.test PDFSuche.py
echo.
echo Fertig: dist\PDFSuche.exe
pause
