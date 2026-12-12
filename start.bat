@echo off
rem Starts the console. OBS must be open with its Virtual Camera started (Controls > Start Virtual Camera).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
start "" http://localhost:8766/
.venv\Scripts\python run2.py %*
pause
