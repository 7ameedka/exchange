@echo off
setlocal EnableDelayedExpansion
title Release - build exe + installer

REM ====================================================================
REM  One command that produces the final Setup file, ready to distribute.
REM
REM  Why fixes cannot go into installer.iss directly:
REM  Inno Setup knows nothing about Python. All it does is copy the
REM  contents of dist\Sarafa\ onto the user's machine. The program
REM  code is compiled and packed INSIDE Sarafa.exe itself, so any
REM  edit to a .py file never reaches the user unless the exe is rebuilt.
REM
REM  This script therefore does both steps, and skips the (slow) exe
REM  build automatically when no code changed since the last one - so
REM  editing installer.iss alone finishes in seconds.
REM
REM  Force a full rebuild:   release.bat full
REM
REM  NOTE: this file is deliberately ASCII-only. cmd.exe reads .bat files
REM  in the OEM codepage, so Arabic text here corrupts the parser and the
REM  script dies on unrelated lines. Arabic belongs in the .ps1 helper,
REM  which is UTF-8 with BOM and read correctly by PowerShell.
REM ====================================================================

set "SRC_CHANGED=0"
if /I "%~1"=="full" set "SRC_CHANGED=1"

echo ================================================================
echo   Release build
echo ================================================================
echo.

REM ----- 1) Did any source change since the last exe? -----
REM Fail-safe rule: any doubt means rebuild. Shipping a stale exe inside
REM a fresh installer is a silent failure that only surfaces on the
REM customer's machine.
if "%SRC_CHANGED%"=="1" (
    echo [1/3] Full rebuild requested.
    goto :check_done
)

REM The verdict is read from the FIRST FIELD of the output, not from
REM errorlevel: `for /f` does not propagate the exit code of the command
REM it runs - the loop itself always succeeds and masks it. That bit once,
REM detecting a change and then skipping the build anyway.
set "FLAG="
set "VERDICT="
for /f "usebackq tokens=1,* delims=|" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -File "tools\needs_rebuild.ps1"`) do (
    set "FLAG=%%A"
    set "VERDICT=%%B"
)
if not "!FLAG!"=="0" (
    REM Anything other than a clean "0" means rebuild, including an empty
    REM or unreadable answer - never assume the exe is current.
    set "SRC_CHANGED=1"
    if "!FLAG!"=="" (
        echo [1/3] Rebuild needed - the change check returned nothing.
    ) else (
        echo [1/3] Rebuild needed - !VERDICT!
    )
) else (
    echo [1/3] !VERDICT!  - skipping the exe build.
)
:check_done
echo.

REM ----- 2) Build the exe when needed -----
if "%SRC_CHANGED%"=="0" goto :skip_build

echo [2/3] Building Sarafa.exe (about two minutes)...
python -m pip install --upgrade pyinstaller PySide6 google-auth google-auth-oauthlib google-api-python-client cryptography openpyxl --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install the required packages. Check your internet connection.
    pause
    exit /b 1
)

REM No --clean on purpose: the build\ cache saves roughly a third of the
REM time. For a guaranteed-clean rebuild use build_exe.bat instead.
python -m PyInstaller --noconfirm Sarafa.spec
if errorlevel 1 (
    echo.
    echo [ERROR] The build failed. Check the messages above.
    pause
    exit /b 1
)

REM Without style.qss the program still starts, but with no styling at
REM all - a failure that is very easy to miss until a customer opens it.
if exist "dist\Sarafa\_internal\qt_app\style.qss" goto :assets_ok
if exist "dist\Sarafa\qt_app\style.qss" goto :assets_ok
echo [ERROR] style.qss is missing from the build output.
echo Check the "datas" list inside Sarafa.spec.
pause
exit /b 1
:assets_ok
echo       UI assets bundled - looks good.
goto :build_done

:skip_build
echo [2/3] Skipped.

:build_done
echo.

REM ----- 3) Compile the installer -----
set "ISCC="
for %%P in (
  "C:\Program Files\Inno Setup 7\ISCC.exe"
  "C:\Program Files (x86)\Inno Setup 7\ISCC.exe"
  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
  "C:\Program Files\Inno Setup 6\ISCC.exe"
) do if not defined ISCC if exist %%P set "ISCC=%%~P"

if not defined ISCC (
    echo [ERROR] Inno Setup was not found.
    echo Download it from: https://jrsoftware.org/isdl.php
    pause
    exit /b 1
)

echo [3/3] Compiling the installer...
"%ISCC%" /Q installer.iss
if errorlevel 1 (
    echo.
    echo [ERROR] The installer failed to compile. Check the messages above.
    pause
    exit /b 1
)

echo.
echo ================================================================
echo   Done. The Setup file is in:  installer_output\
echo.
REM Newest only. The folder still holds installers built under the old
REM program names, and listing them all makes it unclear which to ship.
for /f "delims=" %%F in ('dir /b /o-d "installer_output\*.exe" 2^>nul') do (
    echo     %%F
    goto :listed
)
:listed
echo.
echo   REMINDER: bump MyAppVersion in installer.iss before each release
echo   so users can tell the new build apart from the old one.
echo ================================================================
echo.
pause
