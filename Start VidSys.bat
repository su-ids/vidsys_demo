@echo off
rem Windows: double-click to set up (first time) and open VidSys in your browser.
cd /d "%~dp0"
title VidSys
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 scripts\launcher.py
    goto done
)
where python >nul 2>nul
if %errorlevel%==0 (
    python scripts\launcher.py
    goto done
)
echo VidSys needs Python 3.13. Opening the download page...
echo Install it with "Add python.exe to PATH" ticked, then double-click Start VidSys again.
start "" "https://www.python.org/downloads/release/python-31311/"
pause
exit /b 1
:done
if errorlevel 1 pause
