# Windows 任务计划配置脚本 — 以管理员身份运行
# 用法: 右键 PowerShell → 以管理员身份运行 → 执行此脚本
$projectRoot = "D:\claude_project"
$pythonExe = (Get-Command python).Source

# 创建包装批处理：设置 PYTHONPATH + 执行 python
$wrapper = @"
@echo off
set PYTHONPATH=$projectRoot
cd /d $projectRoot
"$pythonExe" -u %* 2>&1 >> "$projectRoot\hot_stock_agent\logs\task_%date:~0,4%%date:~5,2%%date:~8,2%.log"
"@
$wrapperDir = "$projectRoot\hot_stock_agent\scripts"
New-Item -ItemType Directory -Force -Path "$projectRoot\hot_stock_agent\logs" | Out-Null
$wrapperPath = "$wrapperDir\run_task.bat"
$wrapper | Out-File -FilePath $wrapperPath -Encoding ASCII

# 任务1: 盘前预测 08:30
$action1 = New-ScheduledTaskAction -Execute $wrapperPath `
    -Argument "hot_stock_agent/main.py --mode pre_market"
$trigger1 = New-ScheduledTaskTrigger -Daily -At 08:30
Register-ScheduledTask -TaskName "HotStock-Premarket" `
    -Action $action1 -Trigger $trigger1 `
    -Description "A股热门股预测 - 盘前 08:30" -Force

# 任务2: 开盘校验 09:35
$action2 = New-ScheduledTaskAction -Execute $wrapperPath `
    -Argument "hot_stock_agent/main.py --mode opening"
$trigger2 = New-ScheduledTaskTrigger -Daily -At 09:35
Register-ScheduledTask -TaskName "HotStock-OpeningCheck" `
    -Action $action2 -Trigger $trigger2 `
    -Description "A股热门股预测 - 开盘校验 09:35" -Force

# 任务3: 盘中快照 10:00-14:30 (6 个时间点)
$intradayTimes = @("10:00", "10:30", "11:00", "13:30", "14:00", "14:30")
foreach ($time in $intradayTimes) {
    $t = $time.Replace(':','')
    $action3 = New-ScheduledTaskAction -Execute $wrapperPath `
        -Argument "hot_stock_agent/main.py --mode intraday --time $t"
    $trigger3 = New-ScheduledTaskTrigger -Daily -At $time
    Register-ScheduledTask -TaskName "HotStock-Intraday-$t" `
        -Action $action3 -Trigger $trigger3 `
        -Description "A股热门股预测 - 盘中快照 $time" -Force
}

# 任务4: 盘后复盘 15:10
$action4 = New-ScheduledTaskAction -Execute $wrapperPath `
    -Argument "hot_stock_agent/main.py --mode review"
$trigger4 = New-ScheduledTaskTrigger -Daily -At 15:10
Register-ScheduledTask -TaskName "HotStock-Review" `
    -Action $action4 -Trigger $trigger4 `
    -Description "A股热门股预测 - 盘后复盘 15:10" -Force

Write-Host "任务计划配置完成:"
Write-Host "  08:30 - HotStock-Premarket"
Write-Host "  09:35 - HotStock-OpeningCheck"
Write-Host "  10:00-14:30 - HotStock-Intraday-* (6个)"
Write-Host "  15:10 - HotStock-Review"
Write-Host ""
Write-Host "查看: taskschd.msc"
Write-Host "删除: Unregister-ScheduledTask -TaskName 'HotStock-*'"
