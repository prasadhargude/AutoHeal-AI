@echo off
setlocal enableextensions

pushd "%~dp0"

set "WIPE_VOLUMES=0"
set "NO_PAUSE=0"
for %%A in (%*) do (
    if /I "%%~A"=="--wipe" set "WIPE_VOLUMES=1"
    if /I "%%~A"=="--no-pause" set "NO_PAUSE=1"
)

echo ============================================================================
echo   AutoHeal AI - Clean Shutdown
echo ============================================================================
echo.

where docker >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Docker CLI not found on PATH.
    goto :done_err
)

if "%WIPE_VOLUMES%"=="1" (
    echo [WARN] Stopping containers and removing persistent Docker volumes ^(-v^)...
    docker compose down -v --remove-orphans
) else (
    echo Stopping AutoHeal AI containers ^(preserving database & metric volumes^)...
    docker compose down --remove-orphans
)

if errorlevel 1 (
    echo [ERROR] docker compose down returned an error.
    goto :done_err
)

echo.
echo Stopping disposable demo target container if running...
if exist "docker-compose.demo.yml" (
    docker compose -p autoheal-demo -f docker-compose.demo.yml down >nul 2>&1
)

echo [OK] AutoHeal AI containers stopped cleanly.
echo      To delete persistent volumes as well, run: stop-autoheal.bat --wipe
if "%NO_PAUSE%"=="0" pause
popd
exit /b 0

:done_err
if "%NO_PAUSE%"=="0" pause
popd
exit /b 1

