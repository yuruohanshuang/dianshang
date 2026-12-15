"""One web process and an optional, owned PDD bridge. No process-name based shutdown."""
import argparse
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn
from .config import BASE_DIR


def main(argv=None):
    parser = argparse.ArgumentParser(description="客服工作台")
    parser.add_argument("--shop", action="store_true", help="连接拼多多，默认人工审核")
    parser.add_argument("--auto-send", action="store_true", help="允许发送符合策略的真实回复")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args(argv)
    os.chdir(BASE_DIR)
    marker = Path("data") / f"stop-{args.port}.pid"
    if args.stop:
        marker.touch()
        return 0
    if args.auto_send and not args.shop:
        parser.error("--auto-send 必须与 --shop 一起使用")
    os.environ["PDD_AUTO_SEND"] = "1" if args.auto_send else "0"
    url = f"http://127.0.0.1:{args.port}/"
    print("客服工作台", url, "自动发送已启用" if args.auto_send else
          ("人工确认发送" if args.shop else "仅本地工作台"), flush=True)
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=args.port))
    done = threading.Event()

    def supervise():
        while not server.started:
            if done.wait(0.1):
                return
        marker.unlink(missing_ok=True)
        child = None
        try:
            if args.shop:
                child = subprocess.Popen([sys.executable, "-m", "app.pdd.bridge", "run"])
            if not args.no_open:
                webbrowser.open(url + ("?tab=live" if args.shop else "?full=1"))
            while not done.wait(0.3):
                if marker.exists():
                    marker.unlink(missing_ok=True)
                    server.should_exit = True
                    break
                if child is not None and child.poll() is not None:
                    print("店铺连接已退出，请查看上方日志。本地工作台仍可使用。", flush=True)
                    child = None
        finally:
            if child is not None and child.poll() is None:
                child.terminate()
                child.wait(timeout=8)

    monitor = threading.Thread(target=supervise)
    monitor.start()
    try:
        server.run()
    finally:
        done.set()
        monitor.join()
    return 0
