# Windows 任务计划配置脚本 — 以管理员身份运行
$projectRoot = "D:\claude_project"
$pythonExe = (Get-Command python).Source
$scriptDir = "$projectRoot\hot_stock_agent"

# 任务1: 盘前预测 08:30
$action1 = New-ScheduledTaskAction -Execute $pythonExe `
    -Argument "hot_stock_agent/main.py --mode pre_market" `
    -WorkingDirectory $projectRoot
$trigger1 = New-ScheduledTaskTrigger -Daily -At 08:30
Register-ScheduledTask -TaskName "HotStock-Premarket" `
    -Action $action1 -Trigger $trigger1 `
    -Description "A股热门股预测 - 盘前 08:30"

# 任务2: 开盘校验 09:35
$action2 = New-ScheduledTaskAction -Execute $pythonExe `
    -Argument "hot_stock_agent/main.py --mode opening" `
    -WorkingDirectory $projectRoot
$trigger2 = New-ScheduledTaskTrigger -Daily -At 09:35
Register-ScheduledTask -TaskName "HotStock-OpeningCheck" `
    -Action $action2 -Trigger $trigger2 `
    -Description "A股热门股预测 - 开盘校验 09:35"

# 任务3: 盘中快照 10:00-14:30 (6 个时间点)
$intradayTimes = @("10:00", "10:30", "11:00", "13:30", "14:00", "14:30")
foreach ($time in $intradayTimes) {
    $hour = [int]$time.Split(":")[0]
    $minute = [int]$time.Split(":")[1]
    $action3 = New-ScheduledTaskAction -Execute $pythonExe `
        -Argument "hot_stock_agent/main.py --mode intraday --time $($hour)$($minute.ToString('00'))" `
        -WorkingDirectory $projectRoot
    $trigger3 = New-ScheduledTaskTrigger -Daily -At $time
    Register-ScheduledTask -TaskName "HotStock-Intraday-$($time.Replace(':',''))" `
        -Action $action3 -Trigger $trigger3 `
        -Description "A股热门股预测 - 盘中快照 $time"
}

# 任务4: 盘后复盘 15:10
$action4 = New-ScheduledTaskAction -Execute $pythonExe `
    -Argument "hot_stock_agent/main.py --mode review --date (Get-Date -Format 'yyyyMMdd')" `
    -WorkingDirectory $projectRoot
$trigger4 = New-ScheduledTaskTrigger -Daily -At 15:10
Register-ScheduledTask -TaskName "HotStock-Review" `
    -Action $action4 -Trigger $trigger4 `
    -Description "A股热门股预测 - 盘后复盘 15:10"

Write-Host "任务计划配置完成:"
Write-Host "  08:30 - HotStock-Premarket"
Write-Host "  09:35 - HotStock-OpeningCheck"
Write-Host "  10:00-14:30 - HotStock-Intraday-* (6个)"
Write-Host "  15:10 - HotStock-Review"
Write-Host ""
Write-Host "查看: taskschd.msc"
Write-Host "删除: Unregister-ScheduledTask -TaskName 'HotStock-*'"
