@echo off
rem ============================================================
rem  Start SpotP - double-click this file to open SpotP.
rem  First start only: installs the free add-ons SpotP needs.
rem  Everything here is plain text: right-click > Edit to read it.
rem ============================================================
title SpotP
cd /d "%~dp0"

set "PY="
set "PYW="
where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY goto nopython

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto oldpython

%PY% -c "import requests, ytmusicapi, pystray, PIL" >nul 2>nul
if errorlevel 1 goto install
goto start

:install
echo.
echo   Getting SpotP ready (first start only, about a minute)...
echo.
%PY% -m pip install --user --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto pipfail

:start
if "%PY%"=="python" (
    where pythonw >nul 2>nul && set "PYW=pythonw"
) else (
    where pyw >nul 2>nul && set "PYW=pyw -3"
)
if not defined PYW set "PYW=%PY%"
start "" %PYW% SpotP_App.py
exit /b 0

:nopython
echo.
echo   SpotP needs Python (free, from python.org). It isn't installed on this PC.
echo.
choice /C YN /M "  Install Python now"
if errorlevel 2 goto getpython
winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto getpython
echo.
echo   Python is installed. Close this window and double-click Start_SpotP again.
pause
exit /b 0

:oldpython
echo.
echo   SpotP needs Python 3.10 or newer. Please install the latest Python.
goto getpython

:getpython
start "" https://www.python.org/downloads/
echo.
echo   1. Download Python from the page that just opened and run the installer.
echo   2. IMPORTANT: tick "Add python.exe to PATH" on the first screen.
echo   3. Then double-click Start_SpotP again.
echo.
pause
exit /b 1

:pipfail
echo.
echo   SpotP couldn't install its add-ons. Check your internet connection and try again.
echo   (Details are shown above.)
echo.
pause
exit /b 1
