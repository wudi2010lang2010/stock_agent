import os
import sys
import time
import signal
import subprocess

# 添加根目录及父目录到 path 供导入
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
project_root = os.path.dirname(base_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

def kill_process_tree(pid: int):
    """强行关闭进程及其所有子进程 (Windows/Linux 兼容)"""
    if sys.platform == 'win32':
        try:
            # /F 表示强制，/T 表示树形杀死所有子进程
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except Exception:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass

def main():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    project_root = os.path.dirname(base_dir)
    backend_dir = os.path.join(base_dir, "web", "backend")
    frontend_dir = os.path.join(base_dir, "web", "frontend")
    
    print("=" * 60)
    print("   Hot Stock Agent Web MVP 一键双开启动管理器 (Windows/PS)")
    print("=" * 60)
    
    # 1. 启动后端 FastAPI 服务
    print("[Backend] 正在拉起 FastAPI 后端服务 (127.0.0.1:8000)...")
    env = os.environ.copy()
    env_paths = [project_root, base_dir]
    if "PYTHONPATH" in env:
        env_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(env_paths)

    backend_cmd = [
        sys.executable, "-m", "uvicorn", "hot_stock_agent.web.backend.app:app",
        "--host", "127.0.0.1", "--port", "8000",
    ]

    backend_proc = subprocess.Popen(
        backend_cmd,
        cwd=base_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == 'win32' else 0,
    )

    # 等待后端端口绑定与 Lifespan Startup GC 完成
    time.sleep(4)

    # 检查后端是否夭折
    if backend_proc.poll() is not None:
        out = backend_proc.stdout.read().decode() if backend_proc.stdout else ""
        print(f"[Backend] 错误: 后端服务未成功启动。日志:\n{out[-2000:]}")
        sys.exit(1)
        
    print("[Backend] 后端服务拉起成功。")
    
    # 2. 启动前端 Vite 调试服务器
    print("[Frontend] 正在拉起 React+Vite 前端调试服务器 (127.0.0.1:5173)...")
    frontend_cmd = ["npm.cmd" if sys.platform == 'win32' else "npm", "run", "dev"]
    
    frontend_proc = subprocess.Popen(
        frontend_cmd,
        cwd=frontend_dir,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == 'win32' else 0
    )
    
    print("-" * 60)
    print("系统已成功拉起，请在浏览器中访问:")
    print("-> 前端界面: http://127.0.0.1:5173")
    print("-> 后端健康: http://127.0.0.1:8000/api/v1/health")
    print("-> 退出系统: 请在当前命令行窗口按 Ctrl+C")
    print("-" * 60)
    
    try:
        # 持续监控两个子进程状态
        while True:
            time.sleep(1)
            # 如果后端死掉，自动带走前端
            if backend_proc.poll() is not None:
                print("[System] 警告: 后端服务意外退出，系统正在自动关闭前台。")
                break
            # 如果前端死掉，自动带走后端
            if frontend_proc.poll() is not None:
                print("[System] 警告: 前端调试服务器意外退出，系统正在自动关闭后台。")
                break
    except KeyboardInterrupt:
        print("\n[System] 检测到退出信号 (Ctrl+C)，正在安全关闭所有服务...")
    finally:
        # 清理子进程树，杜绝任何孤儿进程
        if frontend_proc.poll() is None:
            print("[Frontend] 正在清理前端进程...")
            kill_process_tree(frontend_proc.pid)
            
        if backend_proc.poll() is None:
            print("[Backend] 正在清理后端进程...")
            kill_process_tree(backend_proc.pid)
            
        # 安全退场，删除可能残留的 pid 文件
        pid_file = os.path.join(backend_dir, "web_server.pid")
        if os.path.exists(pid_file):
            try:
                os.remove(pid_file)
            except Exception:
                pass
                
        print("[System] 所有服务已安全退出。欢迎下次使用！")

if __name__ == '__main__':
    main()
