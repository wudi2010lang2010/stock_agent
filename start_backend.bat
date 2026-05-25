@echo off
setlocal
title HotStockAgent-Backend

set "SCRIPT=%~f0"
set "ROOT=%~dp0"
set "BACKEND_PID=%ROOT%hot_stock_agent\web\backend\web_server.pid"

if not defined HSA_NO_ELEVATE (
    call :EnsureAdmin
    if errorlevel 1 exit /b 1
)

echo [Backend] Cleaning old backend process...
call :KillPort 8000
if exist "%BACKEND_PID%" (
    for /f "usebackq delims=" %%p in ("%BACKEND_PID%") do (
        taskkill /F /T /PID %%p >nul 2>&1
    )
    del /Q "%BACKEND_PID%" >nul 2>&1
)

ping -n 2 127.0.0.1 >nul
call :PortBusy 8000
if errorlevel 1 (
    echo [Backend] Port 8000 is still busy. Run this file as administrator or close the old process.
    if not defined HSA_NO_PAUSE pause
    exit /b 1
)

set "PYTHONPATH=%ROOT%;%ROOT%hot_stock_agent"
echo [Backend] Starting: http://127.0.0.1:8000
"C:\Users\Laptop\miniconda3\python.exe" -m uvicorn hot_stock_agent.web.backend.app:app --host 127.0.0.1 --port 8000
set "EXIT_CODE=%ERRORLEVEL%"

echo [Backend] Backend exited. Cleaning port and pid file...
call :KillPort 8000
del /Q "%BACKEND_PID%" >nul 2>&1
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
