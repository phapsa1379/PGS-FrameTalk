@echo off
setlocal
title PGS-FrameTalk
cd /d "%~dp0"

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js was not found in PATH. Install Node.js 18+ and run this launcher again.
  pause
  exit /b 1
)
where npm >nul 2>nul
if errorlevel 1 (
  echo npm was not found in PATH. Install Node.js 18+ and run this launcher again.
  pause
  exit /b 1
)

if not exist "electron\node_modules\electron\package.json" (
  echo Installing Electron locally ^(first run only^)...
  pushd electron
  call npm install
  if errorlevel 1 (
    popd
    echo Failed to install Electron. Check your internet connection and try again.
    pause
    exit /b 1
  )
  popd
)

echo ============================================================
echo   PGS-FrameTalk - starting desktop app (Electron)
echo ============================================================
pushd electron
call npm start
set EXITCODE=%ERRORLEVEL%
popd
endlocal & exit /b %EXITCODE%
