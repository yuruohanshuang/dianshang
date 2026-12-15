"""用 pywebview 实现的原生桌面窗口。

与旧方案（tkinter + SetParent 搬运 Edge 窗口）的根本区别：
  pywebview 使用系统 WebView2，在窗口内**原生渲染**页面，
  不存在"窗口套窗口"造成的黑屏、错位、焦点丢失。

依赖：pywebview + pythonnet（Windows 下用 EdgeChromium 后端）
"""
from __future__ import annotations

import os
import sys
import threading
import time
import traceback

from ..web.app import make_handler


class DesktopApp:
    def __init__(self, port: int = 8765, db: str = "data/agent.db"):
        self.port = port
        self.db = db
        self.url = f"http://127.0.0.1:{port}"
        self.httpd = None
        self._server_thread = None

    # ---------------- 后端
    def _start_server(self) -> None:
        from http.server import ThreadingHTTPServer
        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port),
                                         make_handler(self.db))
        self._server_thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True)
        self._server_thread.start()
        # 等端口真正可用
        import urllib.request
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"{self.url}/health", timeout=1):
                    return
            except Exception:
                time.sleep(0.1)

    def _stop_server(self) -> None:
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass

    # ---------------- 主入口
    def _already_running(self) -> bool:
        import urllib.request
        try:
            with urllib.request.urlopen(f"{self.url}/health", timeout=1.5) as r:
                return r.status == 200
        except Exception:
            return False

    def run(self) -> int:
        # 已有实例在运行 -> 直接复用，不要再起一个（否则会端口冲突后静默退出）
        if self._already_running():
            self._show_info(
                "客服 Agent 已在运行。\n\n"
                f"浏览器访问：{self.url}\n\n"
                "如果看不到窗口，说明它被最小化或藏在其他窗口后面。\n"
                "需要重启请先在任务管理器结束 pythonw.exe。")
            return 0
        try:
            self._start_server()
        except OSError as e:
            self._show_error(f"端口 {self.port} 被占用，请关闭其他实例后重试。\n\n{e}")
            return 1
        except Exception as e:
            self._show_error(f"后端启动失败：\n{e}")
            return 1

        _log("后端已启动，准备导入 webview")
        try:
            import webview
            _log("webview 导入成功")
        except ImportError:
            self._stop_server()
            self._show_error(
                "缺少 pywebview。请在命令行执行：\n\n    pip install pywebview\n\n"
                "安装后重新启动本程序。")
            return 1

        try:
            _log("创建窗口…")
            window = webview.create_window(
                "客服 Agent 控制台",
                self.url,
                width=1280, height=880,
                min_size=(960, 640),
                background_color="#0f1115",
                text_select=True,
            )
            # 启动后强制把窗口提到最前。
            # 只调 SetForegroundWindow 常被 Windows 前台锁定挡住，
            # 所以用 SetWindowPos + HWND_TOPMOST 强推，几秒后再取消置顶。
            def _bring_front():
                import ctypes
                user32 = ctypes.windll.user32
                HWND_TOPMOST = -1
                HWND_NOTOPMOST = -2
                SWP_NOMOVE = 0x0002
                SWP_NOSIZE = 0x0001
                SWP_SHOWWINDOW = 0x0040
                for _ in range(80):
                    time.sleep(0.25)
                    hwnd = user32.FindWindowW(None, "客服 Agent 控制台")
                    if not hwnd:
                        continue
                    try:
                        user32.ShowWindow(hwnd, 9)     # SW_RESTORE
                        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
                        user32.SetForegroundWindow(hwnd)
                        _log(f"窗口置顶 hwnd={hwnd}")
                        time.sleep(3.0)
                        user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                                            SWP_NOMOVE | SWP_NOSIZE)
                        _log("已取消置顶")
                        return
                    except Exception as e:
                        _log(f"置前失败: {e}")
                        return
            threading.Thread(target=_bring_front, daemon=True).start()

            _log("进入 webview.start()")
            webview.start(debug=False, private_mode=False)
            _log("webview.start() 返回")
        except Exception as e:
            tb = traceback.format_exc()
            _log("窗口异常:\n" + tb)
            self._show_error(f"窗口创建失败：\n{e}")
            return 1
        finally:
            self._stop_server()
        return 0

    @staticmethod
    def _show_info(msg: str) -> None:
        print(msg)
        try:
            import tkinter as tk
            from tkinter import messagebox
            r = tk.Tk(); r.withdraw()
            messagebox.showinfo("客服 Agent", msg)
            r.destroy()
        except Exception:
            pass

    # ---------------- 错误提示
    @staticmethod
    def _show_error(msg: str) -> None:
        print(msg)
        try:
            import webview
            webview.create_window("启动失败", html=(
                "<div style='font-family:Microsoft YaHei;padding:24px;"
                "background:#0f1115;color:#e6e9ef;height:100vh'>"
                f"<h3 style='color:#f85149'>启动失败</h3>"
                f"<pre style='white-space:pre-wrap;color:#8b93a3'>{msg}</pre>"
                "</div>"), width=560, height=320)
            webview.start()
        except Exception:
            try:
                import tkinter as tk
                from tkinter import messagebox
                r = tk.Tk(); r.withdraw()
                messagebox.showerror("客服 Agent 启动失败", msg)
                r.destroy()
            except Exception:
                pass


def _log(msg: str) -> None:
    """pythonw 没有控制台，把关键信息写到文件，出问题能查。"""
    try:
        os.makedirs("logs", exist_ok=True)
        with open(os.path.join("logs", "desktop.log"), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def run(port: int = 8765, db: str = "data/agent.db") -> int:
    _log(f"=== 启动 port={port} db={db} ===")
    try:
        rc = DesktopApp(port, db).run()
        _log(f"=== 退出 rc={rc} ===")
        return rc
    except Exception:
        tb = traceback.format_exc()
        _log("未捕获异常:\n" + tb)
        DesktopApp._show_error("程序异常：\n\n" + tb[-1200:])
        return 1
