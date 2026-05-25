# Hot Stock Agent 启停批处理修复计划

## 问题

当前 `start_backend.bat`、`start_frontend.bat`、`stop.bat` 在 Windows 下不能稳定清理旧进程，导致端口 `8000`、`5173`、`5174` 被旧进程占用，新服务启动失败。

已复现到两个直接问题：

1. `timeout /t 1 /nobreak >nul` 在非交互执行环境里会报 `Input redirection is not supported`。
2. `netstat | findstr` 的端口匹配不稳定，导致监听端口上的旧进程没有被杀掉。

## 修复策略

1. 使用 `ping -n 2 127.0.0.1 >nul` 替代 `timeout`，兼容双击窗口和自动化验证。
2. 使用 PowerShell `Get-NetTCPConnection` 找到监听端口 PID，再用 `taskkill /F /T /PID` 清理进程树。
3. 增加 `hot_stock_agent/web/kill_port.ps1`，从监听 PID 向上识别属于本项目的旧启动父进程，避免只杀子进程后被父进程重拉。
4. 脚本双击运行时自动请求管理员权限，解决旧服务由管理员权限启动后普通窗口无法终止的问题。
5. 保留双击批处理时的 `pause`，但增加 `HSA_NO_PAUSE=1` 和 `HSA_NO_ELEVATE=1` 作为自动化测试开关。
6. 不改前后端服务代码，不改交易策略，不改数据库结构。

## 验收标准

1. 执行 `stop.bat` 后，`8000`、`5173`、`5174` 不再有监听进程。
2. 执行 `start_backend.bat` 能启动后端并返回 `/api/v1/health`。
3. 执行 `start_frontend.bat` 能启动前端并访问 `http://127.0.0.1:5174`。
4. 关闭或执行 `stop.bat` 后，不遗留占用端口的旧进程。
