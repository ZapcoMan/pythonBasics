@echo off
setlocal enabledelayedexpansion
title Sucodesuddos Builder

echo ================================================================
echo  Sucodesuddos Builder
echo  Packages Sucodesuddos.py into an exe and installs it to PATH
echo ================================================================
echo.

REM ---------- 1. Locate Sucodesuddos.py ----------
set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

set "TARGET=%SCRIPT_DIR%\Sucodesuddos.py"
if not exist "%TARGET%" (
    echo [!] Sucodesuddos.py not found next to this build.bat
    pause
    exit /b 1
)
echo [+] Source: %TARGET%

REM ---------- 2. Find Python ----------
echo.
echo [*] Checking Python...
set "PY="
where py >nul 2>&1
if !errorlevel! equ 0 (
    for /f "delims=" %%i in ('where py') do (
        set "PY=%%i"
        goto :py_found
    )
)
:py_found
if not defined PY (
    where python >nul 2>&1
    if !errorlevel! equ 0 (
        for /f "delims=" %%i in ('where python') do (
            set "PY=%%i"
            goto :py_found2
        )
    )
)
:py_found2
if not defined PY (
    echo [!] Python not found. Install Python 3.8+ from python.org
    pause
    exit /b 1
)
echo [+] Python: %PY%

REM ---------- 3. Check PyInstaller ----------
echo.
echo [*] Checking PyInstaller...
"%PY%" -c "import PyInstaller" >nul 2>&1
if !errorlevel! neq 0 (
    echo [*] Installing PyInstaller...
    "%PY%" -m pip install --upgrade pip >nul 2>&1
    "%PY%" -m pip install pyinstaller
    if !errorlevel! neq 0 (
        echo [!] Failed to install PyInstaller
        pause
        exit /b 1
    )
)
echo [+] PyInstaller ready

REM ---------- 4. Build ----------
echo.
echo [*] Building exe (this may take 30-60 seconds)...
pushd "%SCRIPT_DIR%"
"%PY%" -m PyInstaller --onedir --console --name Sucodesuddos --clean --noconfirm "%TARGET%"
set "BUILD_RC=!errorlevel!"
popd

if !BUILD_RC! neq 0 (
    echo [!] Build failed with error code !BUILD_RC!
    pause
    exit /b 1
)

set "BUILT_DIR=%SCRIPT_DIR%\dist\Sucodesuddos"
if not exist "%BUILT_DIR%\Sucodesuddos.exe" (
    echo [!] Build completed but Sucodesuddos.exe not found
    pause
    exit /b 1
)
echo [+] Built: %BUILT_DIR%\Sucodesuddos.exe

REM ---------- 5. Install to LocalAppData ----------
echo.
set "INSTALL_DIR=%LOCALAPPDATA%\Sucodesuddos"
echo [*] Installing to: %INSTALL_DIR%

if exist "%INSTALL_DIR%" (
    echo [*] Removing old installation...
    rmdir /s /q "%INSTALL_DIR%" 2>nul
)
xcopy /E /I /Y /Q "%BUILT_DIR%" "%INSTALL_DIR%" >nul
if not exist "%INSTALL_DIR%\Sucodesuddos.exe" (
    echo [!] Copy failed
    pause
    exit /b 1
)
echo [+] Installed

REM ---------- 6a. Add to user PATH ----------
echo.
echo [*] Adding to user PATH...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$dir = '%INSTALL_DIR%';" ^
  "$p = [Environment]::GetEnvironmentVariable('PATH','User');" ^
  "if ($null -eq $p) { $p = '' }" ^
  "if ($p -notlike ('*' + $dir + '*')) {" ^
  "  $newp = if ($p.TrimEnd(';') -eq '') { $dir } else { $p.TrimEnd(';') + ';' + $dir };" ^
  "  [Environment]::SetEnvironmentVariable('PATH', $newp, 'User');" ^
  "  Write-Host '[+] Added to user PATH.'" ^
  "} else { Write-Host '[=] Already in user PATH.' }"

REM ---------- 6b. Persist project root ----------
echo.
echo [*] Recording project root...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = '%SCRIPT_DIR%';" ^
  "[Environment]::SetEnvironmentVariable('SUCODES_ROOT', $root, 'User');" ^
  "Write-Host ('[+] SUCODES_ROOT = ' + $root)"

if !errorlevel! neq 0 (
    echo [!] Failed to set SUCODES_ROOT
    echo     You can set it manually: setx SUCODES_ROOT "%SCRIPT_DIR%"
    pause
    exit /b 1
)

REM ---------- 7. Done ----------
echo.
echo ================================================================
echo  Done!
echo.
echo  Next steps:
echo    1. Close this window
echo    2. Open a NEW CMD or PowerShell window (any folder)
echo    3. Type: Sucodesuddos
echo.
echo  Project root has been recorded as:
echo    %SCRIPT_DIR%
echo  You do NOT need to cd anymore.
echo ================================================================
echo.
pause
