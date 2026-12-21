@echo off
cd /d "%~dp0"

rem Use the Python launcher if it is installed, otherwise python.
set "PY=python"
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"

rem Install the reply agent's packages the first time (LangGraph, Google client).
%PY% -c "import langgraph, langgraph.checkpoint.sqlite, googleapiclient" >nul 2>nul
if errorlevel 1 (
  echo Installing Python packages for the reply agent...
  %PY% -m pip install -r requirements.txt || goto install_failed
)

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
%PY% server.py --open-browser
if errorlevel 1 (
  echo.
  echo The dashboard could not start. Install Python 3.10 or newer and try again.
  pause
)
exit /b

:install_failed
echo.
echo The Python packages could not be installed. Run "python -m pip install -r requirements.txt" to see why.
pause
exit /b 1

:build_failed
echo.
echo The dashboard build failed. Run "npm --prefix web install" and "npm --prefix web run build" to see why.
pause
exit /b 1
