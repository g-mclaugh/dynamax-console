@echo off
rem Maintainer: look again at the silhouettes the library already ships, remove or rename wrong ones, and push it (opens a page in your browser).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
.venv\Scripts\python tools\audit_silhouettes.py
pause
