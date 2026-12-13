@echo off
setlocal EnableExtensions
title Creator Manager Pro
cd /d "%~dp0"

rem ---- 1) project venv, create it if missing
if not exist ".venv\Scripts\python.exe" (
    echo First run: creating .venv ...
    set "BASEPY="
    py -3.12 -c "import sys" >nul 2>&1 && set "BASEPY=py -3.12"
    if not defined BASEPY python -c "import sys" >nul 2>&1 && set "BASEPY=python"
    if not defined BASEPY (
        echo [ERROR] Python 3.12 not found. Install it and tick "Add python.exe to PATH".
        pause & exit /b 1
    )
    call %%BASEPY%% -m venv .venv
    if errorlevel 1 ( echo [ERROR] Could not create .venv & pause & exit /b 1 )
)
set "PY=.venv\Scripts\python.exe"

rem ---- 2) install requirements if anything is missing (PySide6, Playwright, ...)
rem v1.43.1: a folder check instead of importing them (that took 1-3 s with this console on screen).
rem For a launch with no console at all use the Desktop shortcut / "Creator Manager Pro.vbs".
set "MISSING="
for %%m in (PySide6 playwright openpyxl yt_dlp) do if not exist ".venv\Lib\site-packages\%%m\__init__.py" set "MISSING=1"
if defined MISSING (
    echo Installing requirements, one time only ...
    "%PY%" -m pip install --upgrade pip >nul
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 ( echo [ERROR] pip install failed. & pause & exit /b 1 )
)

rem ---- 3) launch without a console window; fall back to console on error
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" main.py
    exit /b 0
)
"%PY%" main.py
if errorlevel 1 ( echo. & echo App closed with an error, see above. & pause )
exit /b %ERRORLEVEL%
