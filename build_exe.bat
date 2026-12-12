@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name BitNBitChatExport --icon ui\icon.ico --add-data "ui;ui" --exclude-module pymupdf --exclude-module fitz app.py
if errorlevel 1 exit /b 1
echo Ready: dist\BitNBitChatExport.exe
pause
