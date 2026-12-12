@echo off
rem One-time setup: makes a private Python environment in .venv and installs what the console needs.
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.12 first ^(see README, step 1^), then run setup.bat again.
  pause
  exit /b 1
)
py -3.12 -m venv .venv
if errorlevel 1 (
  echo Could not make the environment with Python 3.12. Is Python 3.12 installed? ^(py --list shows the versions you have^)
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installing the packages failed: see the messages above.
  pause
  exit /b 1
)
echo.
echo Setup done. Start OBS's Virtual Camera, then double-click start.bat.
pause
