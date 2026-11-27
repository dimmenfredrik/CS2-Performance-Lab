@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title CS2 Performance Lab

rem The libraries live outside this folder, so every version folder shares one install.
set "VENV=%LOCALAPPDATA%\CS2PerformanceLab\venv"

rem Fallback Python used only if nothing is already installed. A per-user, no-admin install,
rem to a fixed path (so this script finds it again without relying on PATH refreshing mid-run).
set "PYINSTALLVER=3.12.7"
set "PYHOME=%LOCALAPPDATA%\Programs\CS2PerformanceLabPython"

rem ---- Find Python -------------------------------------------------------
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY if exist "%PYHOME%\python.exe" set "PY="%PYHOME%\python.exe""
if not defined PY call :install_python
if not defined PY goto :no_python

rem ---- Install or update the libraries when needed ------------------------
if not exist "%VENV%\Scripts\python.exe" goto :setup
fc /b requirements.txt "%VENV%\requirements.installed" >nul 2>nul
if errorlevel 1 goto :setup
goto :run

:setup
echo Installing the libraries. This takes a few minutes the first time...
echo.
if not exist "%VENV%\Scripts\python.exe" %PY% -m venv "%VENV%"
if errorlevel 1 goto :setup_failed
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :setup_failed
copy /y requirements.txt "%VENV%\requirements.installed" >nul
echo.
echo Setup finished.
echo.

rem ---- Start the app ------------------------------------------------------
:run
echo Starting CS2 Performance Lab... (this window closes when you quit the app from the tray icon)
"%VENV%\Scripts\python.exe" main.py
if errorlevel 1 goto :app_failed
exit /b 0

rem ---- Auto-install Python when it's missing -------------------------------
rem Tries winget first (fast, no download logic of our own); falls back to the official
rem python.org installer run silently, per-user (no admin prompt), to a fixed folder.
:install_python
echo Python was not found on this PC. Installing Python %PYINSTALLVER% for you now...
echo (This needs internet access and takes a minute or two.)
echo.

where winget >nul 2>nul
if errorlevel 1 goto :install_python_direct
winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements >nul 2>nul
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if defined PY goto :install_python_done

:install_python_direct
set "PYEXE=%TEMP%\cs2lab_python_installer.exe"
if exist "%PYEXE%" del /q "%PYEXE%" >nul 2>nul
echo Downloading the official installer from python.org...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference = 'SilentlyContinue'; try { Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/%PYINSTALLVER%/python-%PYINSTALLVER%-amd64.exe' -OutFile '%PYEXE%' -UseBasicParsing } catch { exit 1 }"
if errorlevel 1 (
    echo Could not download Python ^(no internet, or python.org is unreachable from here^).
    exit /b
)
echo Installing Python %PYINSTALLVER% to %PYHOME% ^(no admin rights needed^)...
"%PYEXE%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=0 Include_test=0 TargetDir="%PYHOME%"
if exist "%PYHOME%\python.exe" set "PY="%PYHOME%\python.exe""

:install_python_done
if defined PY (
    echo Python is installed.
    echo.
)
exit /b

:no_python
echo Automatic install didn't work, so please install Python by hand:
echo.
echo 1. Download Python 3.11 or newer from https://www.python.org/downloads/
echo 2. In the installer, tick "Add python.exe to PATH".
echo 3. Double-click start.bat again.
echo.
pause
exit /b 1

:setup_failed
echo.
echo Setup failed. Check your internet connection and try again.
echo If it keeps failing, copy the text above and send it to Claude.
echo.
pause
exit /b 1

:app_failed
echo.
echo The app closed with an error. Copy the text above, and also see the log:
echo   %APPDATA%\CS2PerformanceLab\logs\cs2lab.log
echo.
pause
exit /b 1
