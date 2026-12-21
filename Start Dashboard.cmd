@echo off
cd /d "%~dp0"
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
