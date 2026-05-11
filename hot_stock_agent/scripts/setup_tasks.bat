@echo off
set PYTHON=C:\Users\Laptop\miniconda3\python
set PROJ=D:\claude_project

echo Creating scheduled tasks...

schtasks /Create /SC DAILY /TN "HotStock-Premarket" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode pre_market" /ST 08:30 /F
echo Premarket: %ERRORLEVEL%

schtasks /Create /SC DAILY /TN "HotStock-OpeningCheck" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode opening" /ST 09:35 /F
echo OpeningCheck: %ERRORLEVEL%

schtasks /Create /SC DAILY /TN "HotStock-Intraday-1000" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode intraday --time 1000" /ST 10:00 /F
schtasks /Create /SC DAILY /TN "HotStock-Intraday-1030" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode intraday --time 1030" /ST 10:30 /F
schtasks /Create /SC DAILY /TN "HotStock-Intraday-1100" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode intraday --time 1100" /ST 11:00 /F
schtasks /Create /SC DAILY /TN "HotStock-Intraday-1330" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode intraday --time 1330" /ST 13:30 /F
schtasks /Create /SC DAILY /TN "HotStock-Intraday-1400" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode intraday --time 1400" /ST 14:00 /F
schtasks /Create /SC DAILY /TN "HotStock-Intraday-1430" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode intraday --time 1430" /ST 14:30 /F
schtasks /Create /SC DAILY /TN "HotStock-Review" /TR "%PYTHON% %PROJ%\hot_stock_agent\main.py --mode review" /ST 15:10 /F

echo.
echo === Done ===
echo Check: taskschd.msc
pause
