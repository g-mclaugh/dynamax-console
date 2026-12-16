@echo off
rem Maintainer: review the silhouettes consoles sent, import what you keep, and push it (opens a page in your browser).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
.venv\Scripts\python tools\review_queue.py
pause
