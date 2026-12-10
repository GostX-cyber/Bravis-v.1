@echo off
cd /d "%~dp0"
title Bravis (test mode)
if not exist .venv\Scripts\python.exe (
  echo Bravis isn't installed yet. Double-click install.bat first.
  pause
  exit /b
)
echo Starting Bravis with this window open, so you can see any errors.
.venv\Scripts\python bravis.py
pause
