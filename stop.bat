@echo off
setlocal

set "SCRIPT=%~f0"
set "ROOT=%~dp0"
set "BACKEND_PID=%ROOT%hot_stock_agent\web\backend\web_server.pid"
set "STOP_WARNED=0"

if not defined HSA_NO_ELEVATE (
    call :EnsureAdmin
    if errorlevel 1 exit /b 1
)

echo Stopping Hot Stock Agent...

if exist "%BACKEND_PID%" (
    for /f "usebackq delims=" %%p in ("%BACKEND_PID%") do (
        taskkill /F /T /PID %%p >nul 2>&1
    )
)

call :KillPort 8000
if errorlevel 1 set "STOP_WARNED=1"
call :KillPort 5173
if errorlevel 1 set "STOP_WARNED=1"
call :KillPort 5174
if errorlevel 1 set "STOP_WARNED=1"
taskkill /FI "WINDOWTITLE eq HotStockAgent-*" /F /T >nul 2>&1

del /Q "%BACKEND_PID%" >nul 2>&1
if "%STOP_WARNED%"=="1" (
    echo Stop command finished, but some ports are still occupied. Run stop.bat as administrator or close those processes manually.
    if not defined HSA_NO_PAUSE pause
    exit /b 1
)
echo Done. Ports 8000, 5173 and 5174 have been cleaned.
if not defined HSA_NO_PAUSE pause
exit /b 0

:EnsureAdmin
net session >nul 2>&1
if %ERRORLEVEL%==0 exit /b 0
echo [Admin] Requesting administrator permission...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%SCRIPT%' -Verb RunAs"
exit /b 1

:KillPort
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%hot_stock_agent\web\kill_port.ps1" -Port %~1 -Root "%ROOT%"
exit /b %ERRORLEVEL%
