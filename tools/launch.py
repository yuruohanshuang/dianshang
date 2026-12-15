"""后台启动器：无窗口拉起 监控台 + 轮询器。

设计目标：
- 双击后只弹一个窗口，成功即自动关闭
- 监控台和轮询器都以 pythonw 无窗口运行
- 日志写文件，需要时再看
- 状态写入 data/agent.pid，供 stop.bat 精确停止

用法：
    pythonw tools/launch.py          启动
    python tools/launch.py --status  查看状态
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

PID_FILE = os.path.join(ROOT, "data", "agent.pid")
LOG_DIR = os.path.join(ROOT, "logs")
PYW = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
if not os.path.exists(PYW):
    PYW = sys.executable


def _write_pids(pids: dict) -> None:
    os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
    with open(PID_FILE, "w", encoding="utf-8") as f:
        json.dump(pids, f, ensure_ascii=False, indent=2)


def _read_pids() -> dict:
    try:
        with open(PID_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ 'yes' }}"],
            capture_output=True, text=True, timeout=5)
        return "yes" in out.stdout
    except Exception:
        return False


def _port_open(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5):
            return True
    except Exception:
        return False


def spawn(name: str, args: list[str]) -> int:
    """以无窗口方式启动子进程，输出重定向到日志。"""
    os.makedirs(LOG_DIR, exist_ok=True)
    logpath = os.path.join(LOG_DIR, f"{name}.log")
    logf = open(logpath, "a", encoding="utf-8")
    logf.write(f"\n===== {name} start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
    logf.flush()
    # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    # 只用 CREATE_NO_WINDOW 时，父进程退出会连带终止子进程
    DETACHED_PROCESS = 0x00000008
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    CREATE_NO_WINDOW = 0x08000000
    flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = ROOT
    p = subprocess.Popen([PYW, "-u"] + args, stdout=logf, stderr=logf,
                         creationflags=flags, cwd=ROOT, env=env,
                         close_fds=True)
    return p.pid


def cmd_start(send: bool) -> int:
    pids = _read_pids()

    # 监控台
    if not _port_open(8080):
        pids["dashboard"] = spawn("dashboard", ["tools/dashboard.py"])
        for _ in range(20):
            time.sleep(0.3)
            if _port_open(8080):
                break
    ok_dash = _port_open(8080)

    # 轮询器
    if not _alive(pids.get("poller", 0)):
        args = ["tools/poll.py"]
        if send:
            args.append("--send")
        pids["poller"] = spawn("poller", args)
    _write_pids(pids)

    time.sleep(1.5)
    ok_poll = _alive(pids.get("poller", 0))
    return 0 if (ok_dash and ok_poll) else 1


def cmd_stop() -> int:
    pids = _read_pids()
    for name in ("poller", "dashboard"):
        pid = pids.get(name)
        if pid and _alive(pid):
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           capture_output=True)
    if os.path.exists(PID_FILE):
        os.remove(PID_FILE)
    return 0


def cmd_status() -> int:
    pids = _read_pids()
    print(f"监控台  : {'运行中' if _port_open(8080) else '未运行'}"
          f"  (PID {pids.get('dashboard', '-')})")
    print(f"轮询器  : {'运行中' if _alive(pids.get('poller', 0)) else '未运行'}"
          f"  (PID {pids.get('poller', '-')})")
    print(f"监控页  : http://127.0.0.1:8080")
    print(f"日志目录: {LOG_DIR}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true", help="轮询器进入真实发送模式")
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.stop:
        return cmd_stop()
    if a.status:
        return cmd_status()
    return cmd_start(a.send)


if __name__ == "__main__":
    sys.exit(main())
