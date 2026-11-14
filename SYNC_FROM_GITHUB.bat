@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Creator Manager Pro - Sync from GitHub

rem ===================================================================
rem  SYNC_FROM_GITHUB.bat
rem  Updates this folder (your Clipro folder) to the latest GitHub main.
rem  Safety: local changes and local-only commits are backed up first.
rem  Put this file in the Clipro folder and double-click it.
rem ===================================================================

set "REPO_URL=https://github.com/novaaurora291-ops/Creator-Manager-Pro.git"
set "BRANCH=main"

rem ---- This file is itself updated by git. Run a temp copy so cmd does not
rem ---- read a half-replaced script while git rewrites it.
if /I not "%~1"=="--from-temp" (
    copy /Y "%~f0" "%TEMP%\cmp_sync_from_github.bat" >nul
    call "%TEMP%\cmp_sync_from_github.bat" --from-temp "%~dp0"
    exit /b !ERRORLEVEL!
)

set "PROJECT_DIR=%~2"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
cd /d "%PROJECT_DIR%" || (echo [ERROR] Cannot open "%PROJECT_DIR%" & goto :fail)

echo ============================================================
echo   Creator Manager Pro - Sync from GitHub
echo   Folder : %CD%
echo   Source : %REPO_URL% (%BRANCH%)
echo ============================================================
echo.

rem ---- 1. Git installed?
git --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Git is not installed. Install Git for Windows: https://git-scm.com/download/win
    goto :fail
)

rem ---- timestamp for backups
for /f %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "TS=%%t"
set "BACKUP_DIR=%CD%\_sync_backups\%TS%"

rem ---- 2. First run: folder is not a git repo yet
if not exist ".git" goto :first_run

rem ---- 3. Normal run: make sure origin points to the right repo
for /f "delims=" %%u in ('git remote get-url origin 2^>nul') do set "CUR_URL=%%u"
if not defined CUR_URL (
    git remote add origin "%REPO_URL%"
) else if /I not "!CUR_URL!"=="%REPO_URL%" (
    echo [WARN] origin was "!CUR_URL!" - switching it to %REPO_URL%
    git remote set-url origin "%REPO_URL%"
)

echo Fetching latest from GitHub...
git fetch origin %BRANCH% --prune
if errorlevel 1 (
    echo [ERROR] Could not fetch from GitHub. Check internet / GitHub sign-in.
    goto :fail
)

rem ---- 4. Safety check: uncommitted local changes (modified, deleted, new files)
set "DIRTY="
for /f "delims=" %%s in ('git status --porcelain') do set "DIRTY=1"

rem ---- 5. Safety check: local commits that are not on GitHub
set "AHEAD=0"
git rev-parse --verify HEAD >nul 2>&1 && (
    for /f %%a in ('git rev-list --count origin/%BRANCH%..HEAD 2^>nul') do set "AHEAD=%%a"
)

if defined DIRTY (
    echo.
    echo [NOTE] Local changes found that are NOT on GitHub:
    git status --short
)
if not "!AHEAD!"=="0" (
    echo.
    echo [NOTE] !AHEAD! local commit^(s^) exist that are NOT on GitHub.
)

if defined DIRTY goto :confirm
if not "!AHEAD!"=="0" goto :confirm
goto :update

:confirm
echo.
echo GitHub is the source of truth. If you continue:
echo   - a full copy of this folder is saved to _sync_backups\%TS%
echo   - local changes are also saved in git stash  ^(git stash list^)
echo   - local commits are saved on branch backup/local-%TS%
echo   - then the folder is replaced with the latest GitHub version
echo.
choice /C YN /M "Backup and update now"
if errorlevel 2 (
    echo Cancelled. Nothing was changed.
    goto :end
)
call :backup_folder
if errorlevel 1 goto :fail
if not "!AHEAD!"=="0" (
    git branch "backup/local-%TS%" HEAD
    echo Local commits saved on branch backup/local-%TS%
)
if defined DIRTY (
    git stash push --include-untracked -m "auto-backup before sync %TS%" >nul
    if errorlevel 1 (
        echo [ERROR] git stash failed. Your files are still in _sync_backups\%TS%.
        goto :fail
    )
    echo Local changes saved in git stash "auto-backup before sync %TS%"
)

:update
for /f %%h in ('git rev-parse --short HEAD 2^>nul') do set "OLD=%%h"
git checkout -B %BRANCH% origin/%BRANCH% >nul 2>&1
git reset --hard origin/%BRANCH%
if errorlevel 1 (
    echo [ERROR] Update failed.
    goto :fail
)
git branch --set-upstream-to=origin/%BRANCH% %BRANCH% >nul 2>&1
goto :done

:first_run
echo This folder is not linked to GitHub yet - first-time setup.
echo A full backup of the current folder will be made first.
echo.
choice /C YN /M "Backup this folder and link it to GitHub now"
if errorlevel 2 (
    echo Cancelled. Nothing was changed.
    goto :end
)
call :backup_folder
if errorlevel 1 goto :fail
git init -b %BRANCH% >nul 2>&1 || git init >nul
git remote add origin "%REPO_URL%" 2>nul
echo Fetching latest from GitHub ^(a browser may ask you to sign in to GitHub once^)...
git fetch origin %BRANCH%
if errorlevel 1 (
    echo [ERROR] Could not fetch from GitHub. Check internet / GitHub sign-in / repo access.
    goto :fail
)
rem Overwrites files that also exist on GitHub. Your extra local files stay untouched.
git checkout -f -B %BRANCH% origin/%BRANCH%
if errorlevel 1 (
    echo [ERROR] Checkout failed. Your original files are in _sync_backups\%TS%.
    goto :fail
)
git branch --set-upstream-to=origin/%BRANCH% %BRANCH% >nul 2>&1
set "OLD=none"

:done
for /f %%h in ('git rev-parse --short HEAD') do set "NEW=%%h"
echo.
echo ============================================================
echo   SYNC COMPLETE
echo   Version: !OLD! -^> !NEW!
echo ============================================================
git log -1 --format="  Latest commit: %%h  %%s  (%%cr)"
echo.
if not "!OLD!"=="none" if not "!OLD!"=="!NEW!" (
    echo Files changed in this update:
    git diff --stat !OLD! !NEW! 2>nul
    git diff --quiet !OLD! !NEW! -- requirements.txt 2>nul || (
        echo.
        echo [NOTE] requirements.txt changed - run:  .venv\Scripts\python -m pip install -r requirements.txt
    )
)
echo.
echo Read HANDOFF.md for what changed and what is next.
choice /C YN /M "Run tests now (RUN_TESTS.bat)"
if errorlevel 2 goto :end
call "%CD%\RUN_TESTS.bat"
goto :end

rem -------------------------------------------------------------------
:backup_folder
echo Backing up folder to _sync_backups\%TS% ...
robocopy "%CD%" "%BACKUP_DIR%" /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD "%CD%\_sync_backups" "%CD%\.git" "%CD%\.venv" "%CD%\venv" __pycache__ >nul
if errorlevel 8 (
    echo [ERROR] Backup failed - stopping, nothing was changed.
    exit /b 1
)
echo Backup saved: %BACKUP_DIR%
exit /b 0

:fail
echo.
echo Sync did NOT complete.
pause
exit /b 1

:end
echo.
pause
exit /b 0
