@echo off
cd /d "%~dp0"

rem Build the React app the first time (needs Node.js 20 or newer).
if exist "web\dist\index.html" goto start_server
where npm >nul 2>nul
if errorlevel 1 (
  echo The dashboard needs to be built once, which requires Node.js. Install it from https://nodejs.org and try again.
  pause
  exit /b 1
)
echo Building the dashboard for the first time...
call npm --prefix web install || goto build_failed
call npm --prefix web run build || goto build_failed

:start_server
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 server.py --open-browser
goto finished
:use_python
python server.py --open-browser
:finished
if errorlevel 1 (
  echo.
  echo The dashboard could not start. Install Python 3.10 or newer and try again.
  pause
)
exit /b

:build_failed
echo.
echo The dashboard build failed. Run "npm --prefix web install" and "npm --prefix web run build" to see why.
pause
exit /b 1
