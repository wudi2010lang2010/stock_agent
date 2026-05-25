@echo off
setlocal
title HotStockAgent-Frontend

set "SCRIPT=%~f0"
set "ROOT=%~dp0"
set "FRONTEND_DIR=%ROOT%hot_stock_agent\web\frontend"

if not defined HSA_NO_ELEVATE (
    call :EnsureAdmin
    if errorlevel 1 exit /b 1
)

echo [Frontend] Cleaning old frontend process...
call :KillPort 5173
call :KillPort 5174
ping -n 2 127.0.0.1 >nul
call :PortBusy 5174
if errorlevel 1 (
    echo [Frontend] Port 5174 is still busy. Run this file as administrator or close the old process.
    if not defined HSA_NO_PAUSE pause
    exit /b 1
)

cd /d "%FRONTEND_DIR%"
echo [Frontend] Starting: http://127.0.0.1:5174
call npm run dev -- --host 0.0.0.0 --port 5174 --strictPort
set "EXIT_CODE=%ERRORLEVEL%"

echo [Frontend] Frontend exited. Cleaning ports...
call :KillPort 5173
call :KillPort 5174
if not defined HSA_NO_PAUSE pause
exit /b %EXIT_CODE%

:EnsureAdmin
net session >nul 2>&1
if %ERRORLEVEL%==0 exit /b 0
echo [Admin] Requesting administrator permission...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%SCRIPT%' -Verb RunAs"
exit /b 1

:KillPort
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%hot_stock_agent\web\kill_port.ps1" -Port %~1 -Root "%ROOT%"
exit /b %ERRORLEVEL%

:PortBusy
powershell -NoProfile -ExecutionPolicy Bypass -Command "if (Get-NetTCPConnection -LocalPort %~1 -State Listen -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
set "BUSY_RC=%ERRORLEVEL%"
exit /b %BUSY_RC%
