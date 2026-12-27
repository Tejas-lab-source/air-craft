@echo off
rem Starts the server and the web page. Double-click it, or type .\start.cmd in PowerShell.
setlocal
cd /d "%~dp0"

set PY=python
if exist "backend\.venv\Scripts\python.exe" set "PY=%CD%\backend\.venv\Scripts\python.exe"
"%PY%" -c "import fastapi, jsbsim" 2>nul
if errorlevel 1 (
  echo The Python part is not installed. See "Install on Windows" in README.md.
  goto failed
)

where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is not installed. Get version 24 LTS from https://nodejs.org
  goto failed
)

if not exist "frontend\node_modules" (
  echo Installing the web page. This is needed only once.
  call npm ci --prefix frontend
  if errorlevel 1 goto failed
)

cd backend
"%PY%" -m aircraft.cli start %*
if errorlevel 1 goto failed
exit /b 0

:failed
rem Keeps the window open after a double-click, so that the reason can be read.
if not defined CI pause
exit /b 1
