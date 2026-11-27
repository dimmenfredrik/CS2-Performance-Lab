@echo off
setlocal
cd /d "%~dp0"
title CS2 Performance Lab

rem The libraries live outside this folder, so every version folder shares one install.
set "VENV=%LOCALAPPDATA%\CS2PerformanceLab\venv"

rem ---- Find Python -------------------------------------------------------
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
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

:no_python
echo Python was not found on this PC.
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
