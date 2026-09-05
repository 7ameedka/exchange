@echo off
title Building Sarafa.exe
echo ================================================================
echo   Building Sarafa.exe  (PySide6 interface)
echo ================================================================
echo.

REM ----- Check that Python is installed -----
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found on this computer.
    echo Please install it first from: https://python.org
    echo Make sure to check "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)

echo [1/3] Installing required packages (PyInstaller, PySide6, Google Drive libs, encryption, Excel)...
python -m pip install --upgrade pyinstaller PySide6 google-auth google-auth-oauthlib google-api-python-client cryptography openpyxl --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install required packages. Check your internet connection.
    pause
    exit /b 1
)

echo.
echo [2/3] Building the executable file, this may take a few minutes...
REM The .spec file holds the full build recipe: entry point run_qt.py, the
REM bundled UI assets (style.qss + ui\*.ui), and the excluded Qt modules.
REM Edit Sarafa.spec rather than adding flags here.
python -m PyInstaller --noconfirm --clean Sarafa.spec

if errorlevel 1 (
    echo.
    echo [ERROR] The build failed. Check the messages above for details.
    pause
    exit /b 1
)

echo.
echo [3/3] Verifying that the UI assets were bundled...
REM Without style.qss the program still starts, but completely unstyled -
REM a failure that is easy to miss until a customer opens it.
if exist "dist\Sarafa\_internal\qt_app\style.qss" goto assets_ok
if exist "dist\Sarafa\qt_app\style.qss" goto assets_ok
echo [ERROR] style.qss is missing from the build output.
echo The program would start with no styling at all.
echo Check the "datas" list inside Sarafa.spec.
pause
exit /b 1

:assets_ok
echo       UI assets found - build looks good.

echo.
echo ================================================================
echo   Your program is ready inside this folder:
echo   dist\Sarafa\
echo.
echo   Run "Sarafa.exe" inside that folder to start the program.
echo   You can copy that whole folder to any other Windows computer
echo   and it will run there directly, no Python installation needed.
echo.
echo   IMPORTANT - open the built exe once before distributing it, and
echo   confirm the window looks styled (dark sidebar, coloured buttons).
echo   A plain grey window means the UI assets were not bundled.
echo.
echo   To use automatic Google Drive backup, copy your "credentials.json"
echo   file (see GOOGLE_DRIVE_SETUP.md) into this same "dist\Sarafa\"
echo   folder, next to Sarafa.exe.
echo ================================================================
echo.
echo To build a full Setup.exe installer instead of just a folder,
echo use the installer.iss file together with the free Inno Setup tool
echo (see BUILD_EXE.md for details).
echo.
pause
