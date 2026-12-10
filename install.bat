@echo off
setlocal
cd /d "%~dp0"
title Bravis installer
echo.
echo  =====================================
echo     Bravis installer
echo  =====================================
echo.

rem ---------- 1. Python
set "PY="
where py >nul 2>nul && (py -3.12 -V >nul 2>nul && set "PY=py -3.12")
if not defined PY (
  echo [1/5] Python not found. Installing Python 3.12...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  if errorlevel 1 (
    echo.
    echo ERROR: Python 3.12 could not be installed automatically.
    echo Install Python 3.12 from python.org, then run install.bat again.
    pause
    exit /b 1
  )
  echo.
  echo Python installation finished. Close this window and double-click install.bat again.
  pause
  exit /b 0
)
echo [1/5] Python found.

rem ---------- 2. Packages
echo [2/5] Installing Bravis packages, about 270 MB. Progress shows below...
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
if not exist .venv\Scripts\python.exe (
  echo Could not create the Python environment.
  echo Install Python 3.12 from python.org, tick "Add python.exe to PATH", then run this again.
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip --disable-pip-version-check
if errorlevel 1 (
  echo Updating pip failed. Check your internet connection and run install.bat again.
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo Installing packages failed. Send a screenshot of this window to support.
  pause
  exit /b 1
)

rem ---------- 3. Speech model
echo [3/5] Downloading the speech model chosen in settings.json, 75 to 500 MB...
.venv\Scripts\python -c "from faster_whisper import WhisperModel; from settings import S; m=S.get('whisper_model','base.en'); print('Model:', m); WhisperModel(m, device='cpu', compute_type='int8'); print('Speech model ready')"
if errorlevel 1 (
  echo.
  echo ERROR: The Bravis speech model could not be downloaded or loaded.
  echo Check your internet connection and available disk space, then run install.bat again.
  pause
  exit /b 1
)

rem ---------- 4. AI brain
echo [4/5] Setting up the AI brain: Ollama plus a 2 GB model...
set "OLLAMA="
where ollama >nul 2>nul && set "OLLAMA=ollama"
if not defined OLLAMA if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not defined OLLAMA (
  winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
)
if defined OLLAMA (
  "%OLLAMA%" list >nul 2>nul || (start "" /min "%OLLAMA%" serve & timeout /t 5 >nul)
  "%OLLAMA%" pull llama3.2
  if errorlevel 1 echo WARNING: Ollama could not download llama3.2. Bravis can open, but local AI commands will not work until you run: ollama pull llama3.2
) else (
  echo Could not install Ollama automatically. Get it from ollama.com, then run: ollama pull llama3.2
)

rem ---------- 5. Shortcuts
echo [5/5] Creating desktop and startup shortcuts...
powershell -NoProfile -Command "$w=New-Object -ComObject WScript.Shell; $target='%CD%\.venv\Scripts\pythonw.exe'; $args='\"%CD%\bravis.py\"'; $s=$w.CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Bravis.lnk'); $s.TargetPath=$target; $s.Arguments=$args; $s.WorkingDirectory='%CD%'; $s.Description='Personal AI assistant'; $s.Save(); $startup=[Environment]::GetFolderPath('Startup'); $a=$w.CreateShortcut($startup+'\Bravis.lnk'); $a.TargetPath=$target; $a.Arguments=$args; $a.WorkingDirectory='%CD%'; $a.Description='Start your personal AI assistant when you sign in'; $a.Save()"
if errorlevel 1 echo WARNING: Shortcuts could not be created. You can still start the app with run.bat.

echo.
echo  Done! Starting Bravis now. Next time, open it from the Bravis icon on your desktop.
start "" ".venv\Scripts\pythonw.exe" "%CD%\bravis.py"
pause
