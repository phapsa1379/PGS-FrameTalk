@echo off
setlocal
title PGS-FrameTalk
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10+ was not found on PATH. Install Python and try again.
  pause
  exit /b 1
)

rem Install the three web UI packages only when they are missing.
python -c "import fastapi, uvicorn, websockets" >nul 2>nul
if errorlevel 1 (
  echo Installing web UI dependencies ^(fastapi, uvicorn, websockets^)...
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo Failed to install dependencies. Run manually: python -m pip install -r requirements.txt
    pause
    exit /b 1
  )
)

echo ============================================================
echo   PGS-FrameTalk - local-first bilingual video player and tutor
echo ============================================================
echo Starting PGS-FrameTalk at http://127.0.0.1:8000 ...
echo Press Ctrl+C in this window to stop the server.
python app.py --open %*
set "APP_EXIT=%ERRORLEVEL%"
rem Always wipe everything inside tmp\ after the server exits, then recreate an empty tmp folder.
if exist "%~dp0tmp" rmdir /s /q "%~dp0tmp"
if not exist "%~dp0tmp" mkdir "%~dp0tmp"
if not "%APP_EXIT%"=="0" pause
endlocal
