@echo off
cd /d "%~dp0"
title Bravis (diagnostic mode)
if not exist .venv\Scripts\python.exe (
  echo Bravis isn't installed yet. Double-click install.bat first.
  pause
  exit /b 1
)
echo Diagnostic mode: this message is normal. Any Bravis errors will appear below.
.venv\Scripts\python --version
.venv\Scripts\python bravis.py
set "BRAVIS_EXIT=%ERRORLEVEL%"
if not "%BRAVIS_EXIT%"=="0" echo Bravis exited with error code %BRAVIS_EXIT%.
pause
