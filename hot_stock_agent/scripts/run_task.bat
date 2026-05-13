@echo off
set PYTHONPATH=D:\claude_project
cd /d D:\claude_project
C:\Users\Laptop\miniconda3\python.exe -u %* 2>&1 >> D:\claude_project\hot_stock_agent\logs\task_%date:~0,4%%date:~5,2%%date:~8,2%.log
