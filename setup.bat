@echo off
rem One-time setup: makes a private Python environment in .venv and installs what the console needs.
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.14 first ^(see README, step 1^), then run setup.bat again.
  pause
  exit /b 1
)
set PYV=
for %%v in (3.14 3.13 3.12 3.11) do (
  if not defined PYV (
    py -%%v -c "pass" >nul 2>nul && set PYV=%%v
  )
)
if not defined PYV (
  echo No supported Python found. The console needs Python 3.11 to 3.14 ^(3.15 is not supported yet^).
  echo Install Python 3.14 ^(see README, step 1^), then run setup.bat again. Installed versions:
  py --list
  pause
  exit /b 1
)
echo Using Python %PYV%
if exist .venv rmdir /s /q .venv
py -%PYV% -m venv .venv
if errorlevel 1 (
  echo Could not make the environment with Python %PYV%.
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
