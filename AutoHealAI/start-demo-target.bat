@echo off
setlocal enableextensions

pushd "%~dp0"

set "ACTION=%~1"
if /I "%ACTION%"=="stop" (
    echo Stopping disposable demo target container ^(autoheal-demo-target^)...
    docker compose -p autoheal-demo -f docker-compose.demo.yml down
    popd
    exit /b %errorlevel%
)

echo ============================================================================
echo   AutoHeal AI - Start Disposable Demo Target ^(Port 8081^)
echo ============================================================================
echo.

docker compose -p autoheal-demo -f docker-compose.demo.yml up -d
if errorlevel 1 (
    echo [ERROR] Failed to start autoheal-demo-target.
    popd
    exit /b 1
)

echo Waiting for http://127.0.0.1:8081/health ...
set /a TRIES=0
:wait_demo
curl.exe -fsS "http://127.0.0.1:8081/health" >nul 2>&1
if not errorlevel 1 goto :demo_up
set /a TRIES+=1
if %TRIES% GEQ 15 (
    echo [WARN] Demo target did not respond yet. Check: docker logs autoheal-demo-target
    popd
    exit /b 1
)
timeout /t 1 /nobreak >nul
goto :wait_demo

:demo_up
echo [OK] autoheal-demo-target is UP at http://127.0.0.1:8081/health
echo.
echo Useful commands ^(PowerShell^):
echo   Check health : Invoke-RestMethod http://127.0.0.1:8081/health
echo   Inject fault : Invoke-RestMethod http://127.0.0.1:8081/fault/inject -Method POST -ContentType "application/json" -Body "{\"target\":\"autoheal-demo-target\",\"fault_type\":\"HTTP_503_OUTAGE\"}"
echo   Clear fault  : Invoke-RestMethod http://127.0.0.1:8081/fault/clear  -Method POST -ContentType "application/json" -Body "{\"target\":\"autoheal-demo-target\"}"
echo   Stop target  : start-demo-target.bat stop
echo.
popd
exit /b 0

