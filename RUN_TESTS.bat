@echo off
setlocal EnableExtensions
title Creator Manager Pro - Run Tests
cd /d "%~dp0"

echo ============================================================
echo   Creator Manager Pro - Test Runner
echo ============================================================
echo.

rem ---- pick Python: project venv first, then py launcher, then python on PATH
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY (
    py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
)
if not defined PY (
    python -c "import sys" >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [ERROR] Python not found. Install Python 3.12 and tick "Add python.exe to PATH".
    goto :fail
)
echo Using Python: %PY%
%PY% --version

rem ---- make sure PySide6 is installed
%PY% -c "import PySide6" >nul 2>&1
if errorlevel 1 (
    echo.
    echo PySide6 is not installed for this Python.
    choice /C YN /M "Install requirements.txt now"
    if errorlevel 2 goto :fail
    %PY% -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] pip install failed.
        goto :fail
    )
)

echo.
echo ---- Running tests ------------------------------------------
%PY% -m unittest discover -s tests -v
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" (
    echo ============================================================
    echo   ALL TESTS PASSED
    echo ============================================================
) else (
    echo ============================================================
    echo   TESTS FAILED  - see the errors above
    echo ============================================================
)
echo.
pause
exit /b %RESULT%

:fail
echo.
pause
exit /b 1
