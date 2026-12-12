@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installation failed. Install Python 3.10+ and try again.
  pause
  exit /b 1
)
start "" .venv\Scripts\pythonw.exe app.py %*
