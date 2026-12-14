@echo off
rem Updates the console (only for a copy made with git clone). Your learnt silhouettes live in the local folder and are never touched.
cd /d "%~dp0"
if not exist .git (
  echo This copy was not made with git clone. Download the new ZIP instead, see "Updating" in the README.
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
rem windows file modes make git think every file changed
git config core.fileMode false
rem move anything an older version learnt into the tracked folder out to local\, so git has nothing to clash with
.venv\Scripts\python -c "import sys; sys.path.insert(0,'bridge'); import spots; print('Moved', spots.migrate(), 'learnt files to local')"
rem the type-label file an older version edited: its labels were just copied to local, so restore the shipped one
git checkout -- bridge/silhouettes/types.json 2>nul
git pull --ff-only
if errorlevel 1 (
  echo.
  echo The update failed. Take a screenshot of this window and send it. Nothing of yours was deleted.
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install -q -r requirements.txt
echo.
echo Updated. Start the console with start.bat.
pause
