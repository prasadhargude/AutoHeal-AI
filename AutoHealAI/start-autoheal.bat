@echo off
setlocal enableextensions enabledelayedexpansion

pushd "%~dp0"

set "NO_BROWSER=0"
set "NO_PAUSE=0"
for %%A in (%*) do (
    if /I "%%~A"=="--no-browser" set "NO_BROWSER=1"
    if /I "%%~A"=="--no-pause" set "NO_PAUSE=1"
)

echo ============================================================================
echo   AutoHeal AI - Full Stack Startup Sequence (Docker Compose)
echo ============================================================================
echo.

REM ----------------------------------------------------------------------------
REM [1/7] Verify Docker CLI, Docker Daemon, and Docker Compose v2
REM ----------------------------------------------------------------------------
echo [1/7] Checking Docker Desktop and Docker Compose...
where docker >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Docker CLI was not found on PATH.
    echo         Please install Docker Desktop and re-run this script.
    goto :fail
)

docker info >nul 2>&1
if not errorlevel 1 goto :docker_ready

echo [WARN] Docker daemon is not responding yet. Attempting to launch Docker Desktop...
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" (
    start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
)
set /a DOCKER_WAIT=0
:wait_docker
timeout /t 3 /nobreak >nul
docker info >nul 2>&1
if not errorlevel 1 goto :docker_ready
set /a DOCKER_WAIT+=3
if !DOCKER_WAIT! GEQ 60 (
    echo [ERROR] Docker daemon did not become ready within 60 seconds.
    echo         Start Docker Desktop manually until it shows "Engine running", then retry.
    goto :fail
)
goto :wait_docker
:docker_ready

docker compose version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Docker Compose v2 plugin was not found - "docker compose version" failed.
    goto :fail
)
echo       Docker daemon and Compose v2 are ready.
echo.

REM ----------------------------------------------------------------------------
REM [2/7] Ensure .env configuration exists and load host ports
REM ----------------------------------------------------------------------------
echo [2/7] Checking environment configuration (.env)...
if not exist ".env" (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo       Created .env from .env.example.
    ) else (
        echo [ERROR] Neither .env nor .env.example was found in %CD%.
        goto :fail
    )
) else (
    echo       Using existing .env configuration.
)

set "FRONTEND_PORT=80"
set "GATEWAY_PORT=3000"
set "WEB_SERVICE_PORT=8080"
set "AI_SERVICE_PORT=8000"
set "PROMETHEUS_PORT=9090"
set "GRAFANA_PORT=3001"
set "TEMPO_PORT=3200"

for /f "usebackq tokens=1,* delims==" %%K in (".env") do (
    set "KEY=%%~K"
    if not "!KEY!"=="" if not "!KEY:~0,1!"=="#" (
        if /I "!KEY!"=="FRONTEND_PORT" set "FRONTEND_PORT=%%~L"
        if /I "!KEY!"=="GATEWAY_PORT" set "GATEWAY_PORT=%%~L"
        if /I "!KEY!"=="WEB_SERVICE_PORT" set "WEB_SERVICE_PORT=%%~L"
        if /I "!KEY!"=="AI_SERVICE_PORT" set "AI_SERVICE_PORT=%%~L"
        if /I "!KEY!"=="PROMETHEUS_PORT" set "PROMETHEUS_PORT=%%~L"
        if /I "!KEY!"=="GRAFANA_PORT" set "GRAFANA_PORT=%%~L"
        if /I "!KEY!"=="TEMPO_PORT" set "TEMPO_PORT=%%~L"
    )
)
echo       Ports: Frontend=!FRONTEND_PORT!, Gateway=!GATEWAY_PORT!, Web=!WEB_SERVICE_PORT!, AI=!AI_SERVICE_PORT!, Prometheus=!PROMETHEUS_PORT!, Grafana=!GRAFANA_PORT!
echo.

REM ----------------------------------------------------------------------------
REM [3/7] Build application container images
REM ----------------------------------------------------------------------------
echo [3/7] Building application images (web-service, ai-service, api-gateway, frontend)...
docker compose build web-service ai-service api-gateway frontend
if errorlevel 1 (
    echo [ERROR] Docker image build failed. Inspect the build output above.
    goto :fail
)
echo.

REM ----------------------------------------------------------------------------
REM [4/7] Start PostgreSQL and run Flyway V1-V3 schema migrations
REM ----------------------------------------------------------------------------
echo [4/7] Starting PostgreSQL and running Flyway V1-V3 migrations...
docker compose up -d --wait postgres
if errorlevel 1 (
    echo [ERROR] PostgreSQL failed to start or become healthy.
    goto :fail
)
docker compose up --exit-code-from flyway flyway
if errorlevel 1 (
    echo [ERROR] Flyway schema migration failed.
    goto :fail
)
echo.

REM ----------------------------------------------------------------------------
REM [5/7] Start core services (web-service, ai-service) -> (api-gateway, frontend)
REM ----------------------------------------------------------------------------
echo [5/7] Starting core services and waiting for health checks...
docker compose up -d --wait web-service ai-service
if errorlevel 1 (
    echo [ERROR] web-service or ai-service failed health checks.
    goto :fail
)
docker compose up -d --wait --remove-orphans api-gateway frontend
if errorlevel 1 (
    echo [ERROR] api-gateway or frontend failed health checks.
    goto :fail
)
echo.

REM ----------------------------------------------------------------------------
REM [6/7] Start observability stack (tempo, otel-collector, prometheus, grafana)
REM ----------------------------------------------------------------------------
echo [6/7] Starting observability stack (tempo, otel-collector, prometheus, grafana)...
docker compose up -d tempo otel-collector
if errorlevel 1 (
    echo [ERROR] Failed to start tempo or otel-collector.
    goto :fail
)
docker compose up -d --wait prometheus grafana
if errorlevel 1 (
    echo [ERROR] Prometheus or Grafana failed health checks.
    goto :fail
)
if exist "docker-compose.demo.yml" (
    echo       Starting optional isolated demo target ^(autoheal-demo-target^)...
    docker compose -p autoheal-demo -f docker-compose.demo.yml up -d
)
echo.

REM ----------------------------------------------------------------------------
REM [7/7] Verify HTTP readiness across endpoints
REM ----------------------------------------------------------------------------
echo [7/7] Verifying live HTTP endpoints...
call :check_url "Frontend Nginx" "http://127.0.0.1:!FRONTEND_PORT!/nginx-health" 30
if errorlevel 1 goto :fail
call :check_url "API Gateway" "http://127.0.0.1:!GATEWAY_PORT!/health" 30
if errorlevel 1 goto :fail
call :check_url "Spring Boot Web" "http://127.0.0.1:!WEB_SERVICE_PORT!/actuator/health" 45
if errorlevel 1 goto :fail
call :check_url "FastAPI AI Service" "http://127.0.0.1:!AI_SERVICE_PORT!/health" 30
if errorlevel 1 goto :fail
call :check_url "Frontend -> API Overview" "http://127.0.0.1:!FRONTEND_PORT!/api/overview" 30
if errorlevel 1 goto :fail
call :check_url "Prometheus" "http://127.0.0.1:!PROMETHEUS_PORT!/-/healthy" 30
if errorlevel 1 goto :fail
call :check_url "Grafana" "http://127.0.0.1:!GRAFANA_PORT!/api/health" 30
if errorlevel 1 goto :fail
if exist "docker-compose.demo.yml" call :check_url "Demo Target" "http://127.0.0.1:8081/health" 15

echo.
echo Current Container Status:
docker compose ps
echo.
echo ============================================================================
echo   AutoHeal AI is UP and HEALTHY
echo ============================================================================
echo   SRE Operations UI   : http://localhost:!FRONTEND_PORT!/overview
echo   API Gateway Health  : http://localhost:!GATEWAY_PORT!/health
echo   Spring Boot Web     : http://localhost:!WEB_SERVICE_PORT!/actuator/health
echo   AI Service Docs     : http://localhost:!AI_SERVICE_PORT!/docs
echo   Prometheus UI       : http://localhost:!PROMETHEUS_PORT!
echo   Grafana Dashboards  : http://localhost:!GRAFANA_PORT!
echo   Tempo Ready Check   : http://localhost:!TEMPO_PORT!/ready
echo ============================================================================
echo.

if "!NO_BROWSER!"=="0" (
    echo Opening SRE Operations Platform in your browser...
    start "" "http://localhost:!FRONTEND_PORT!/overview"
)

if "!NO_PAUSE!"=="0" (
    pause
)
popd
exit /b 0

:check_url
set "LABEL=%~1"
set "URL=%~2"
set /a MAX_TRIES=%~3
set /a TRIES=0
:retry_loop
curl.exe -fsS "%URL%" >nul 2>&1
if not errorlevel 1 (
    echo       [OK] !LABEL! ^(!URL!^)
    exit /b 0
)
set /a TRIES+=1
if !TRIES! GEQ !MAX_TRIES! (
    echo       [FAIL] !LABEL! did not respond at !URL!
    exit /b 1
)
timeout /t 2 /nobreak >nul
goto :retry_loop

:fail
echo.
echo [FAILED] Startup did not complete cleanly. Check container logs with:
echo          docker compose ps
echo          docker compose logs --tail 50
if "!NO_PAUSE!"=="0" (
    pause
)
popd
exit /b 1

