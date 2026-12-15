"""桌面客户端 HTTP 服务。

路由：
  GET  /                    主页面（SPA）
  GET  /api/state           监控台数据
  GET  /api/kb              知识库列表
  GET  /api/kb/doc?id=      查看单篇
  POST /api/kb/delete       删除导入的知识
  POST /api/kb/import       导入文本资料
  POST /api/kb/test         测试某句话会怎么回答
  GET  /api/conversations   会话列表
  GET  /api/conversation?id= 会话详情
  POST /api/takeover        暂停/恢复自动回复
  GET  /api/settings        读取设置
  POST /api/settings        保存设置
  GET  /api/llm             LLM 状态
  GET  /api/errors          错误日志
"""
from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ..store import Store
from . import api
from .page import PAGE

ALIVE_WINDOW = 15.0


def make_handler(db_path: str):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):
            pass

        def _send(self, obj, code: int = 200, ctype="application/json; charset=utf-8"):
            data = obj.encode("utf-8") if isinstance(obj, str) else json.dumps(
                obj, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(data)
                self.wfile.flush()
            except Exception:
                pass

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 40 * 1024 * 1024:      # 40MB 上限（base64 会膨胀 ~33%）
                return {}
            if not n:
                return {}
            try:
                return json.loads(self.rfile.read(n).decode("utf-8"))
            except Exception:
                return {}

        def _store(self) -> Store:
            return Store(db_path)

        def do_GET(self):
            u = urlparse(self.path)
            p, q = u.path, parse_qs(u.query)

            if p in ("/", "/index.html"):
                return self._send(PAGE, ctype="text/html; charset=utf-8")
            if p == "/health":
                return self._send({"ok": True, "ts": time.time()})

            try:
                if p == "/api/state":
                    s = self._store()
                    try:
                        return self._send(api.state(s))
                    finally:
                        s.close()
                if p == "/api/kb":
                    return self._send(api.kb_list())
                if p == "/api/kb/doc":
                    return self._send(api.kb_read(q.get("id", [""])[0]))
                if p == "/api/conversations":
                    s = self._store()
                    try:
                        return self._send(api.conversations(s))
                    finally:
                        s.close()
                if p == "/api/conversation":
                    s = self._store()
                    try:
                        return self._send(api.conversation_detail(
                            s, q.get("id", [""])[0]))
                    finally:
                        s.close()
                if p == "/api/settings":
                    return self._send(api.get_settings())
                if p == "/api/llm":
                    test = q.get("test", ["0"])[0] in ("1", "true", "yes")
                    return self._send(api.llm_status(test=test))
                if p == "/api/llm/presets":
                    return self._send(api.available_models())
                if p == "/api/errors":
                    s = self._store()
                    try:
                        return self._send(api.recent_errors(s))
                    finally:
                        s.close()
            except Exception as e:
                return self._send({"ok": False, "error": str(e)[:200]}, 500)

            return self._send({"error": "not_found"}, 404)

        def do_POST(self):
            u = urlparse(self.path)
            p = u.path
            body = self._body()
            try:
                if p == "/api/kb/delete":
                    return self._send(api.kb_delete(body.get("doc_id", "")))
                if p == "/api/kb/import":
                    name = body.get("name") or "导入资料"
                    text = body.get("text") or ""
                    if not text.strip():
                        return self._send({"ok": False, "error": "内容为空"}, 400)
                    return self._send(api.kb_import_text(
                        name, text, use_llm=body.get("use_llm", True)))
                if p == "/api/kb/upload":
                    return self._send(api.kb_upload(
                        body.get("filename", ""),
                        body.get("data", ""),
                        use_llm=body.get("use_llm", True)))
                if p == "/api/kb/test":
                    q = (body.get("query") or "").strip()
                    if not q:
                        return self._send({"ok": False, "error": "问题为空"}, 400)
                    return self._send(api.kb_test(q, int(body.get("top_k", 3))))
                if p == "/api/takeover":
                    s = self._store()
                    try:
                        return self._send(api.set_auto_reply(
                            s, body.get("conv_id", ""),
                            bool(body.get("enabled", True))))
                    finally:
                        s.close()
                if p == "/api/settings":
                    return self._send(api.update_settings(body.get("settings", {})))
            except Exception as e:
                return self._send({"ok": False, "error": str(e)[:200]}, 500)
            return self._send({"error": "not_found"}, 404)

    return H


def serve(db_path: str = "data/agent.db", host: str = "127.0.0.1",
          port: int = 8080) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(db_path))
    print(f"Agent 客户端: http://{host}:{port}")
    httpd.serve_forever()
