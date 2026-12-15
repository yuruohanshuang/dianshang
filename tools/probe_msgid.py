"""挖真实 msg_id：拦截页面自身的聊天接口响应，找出消息 ID 字段。

用法（需要你先启动带调试端口的 Chrome 并打开客服工作台）：
    python tools/probe_msgid.py --duration 60
然后在该页面点开一个会话、收发一条消息。

思路：
  不主动构造请求（参数未知会报 30000），
  而是监听页面自己发出的请求，等它成功后抓响应体。
  这样参数、cookie、签名全部由页面自己处理。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from csagent.cdp.client import CDPSession, list_targets

# 消息类接口的特征
WATCH = ("chat", "msg", "message", "conversation", "session", "plateau", "detroit")
# 可能是消息 ID 的字段名
ID_KEYS = ("msg_id", "msgId", "messageId", "message_id", "id", "clientMsgId",
           "client_msg_id", "msgSn", "msg_sn", "seq", "seqId", "serverId")


class Grabber:
    def __init__(self, sess):
        self.s = sess
        self.pending: list[tuple[str, str]] = []
        self.hits: list[dict] = []

    def on_event(self, method, p):
        if method == "Network.responseReceived":
            url = p.get("response", {}).get("url", "")
            if any(k in url.lower() for k in WATCH):
                self.pending.append((p.get("requestId", ""), url))

    def drain(self):
        while self.pending:
            rid, url = self.pending.pop(0)
            try:
                b = self.s.call("Network.getResponseBody", {"requestId": rid}, timeout=4)
                text = b.get("body", "")
                if b.get("base64Encoded"):
                    import base64
                    text = base64.b64decode(text).decode("utf-8", "replace")
                try:
                    obj = json.loads(text)
                except Exception:
                    continue
                self.hits.append({"url": url, "json": obj, "size": len(text)})
            except Exception:
                pass


def find_id_fields(obj, path="", depth=0, out=None):
    """递归找形似消息 ID 的字段。"""
    if out is None:
        out = []
    if depth > 8:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if k in ID_KEYS and isinstance(v, (str, int)):
                out.append({"path": p, "key": k, "value": str(v)[:40]})
            find_id_fields(v, p, depth + 1, out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:3]):
            find_id_fields(v, f"{path}[{i}]", depth + 1, out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", type=float, default=60)
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--out", default="data/probe/msgid_report.json")
    args = ap.parse_args()

    try:
        pages = [t for t in list_targets(port=args.port) if t.get("type") == "page"]
    except Exception as e:
        print(f"无法连接浏览器调试端口 127.0.0.1:{args.port}")
        print(f"  原因: {str(e)[:100]}")
        print("")
        print("步骤：")
        print("  1) 双击 probe\\launch_chrome.bat")
        print("  2) 在弹出的 Chrome 里登录拼多多商家后台")
        print("  3) 点右下角「客服」→「使用网页版客服平台」")
        print("  4) 重新运行本脚本")
        return 2
    t = next((p for p in pages if "chat-merchant" in p.get("url", "")), None)
    if not t:
        print("未找到客服工作台页面。请先打开 https://mms.pinduoduo.com/chat-merchant/index.html#/")
        print("当前页面:")
        for p in pages:
            print("  ", p.get("url", "")[:90])
        return 2

    s = CDPSession(t["webSocketDebuggerUrl"])
    g = Grabber(s)
    s.on_event(g.on_event)
    s.call("Network.enable")
    s.call("Runtime.enable")

    print(f"监听 {args.duration:.0f}s")
    print("请现在：点开几个会话、发一条消息、刷新一次列表\n")
    t0 = time.time()
    while time.time() - t0 < args.duration:
        time.sleep(1)
        g.drain()
    g.drain()
    s.close()

    print(f"\n捕获 {len(g.hits)} 个消息类响应")
    id_hits: dict[str, int] = {}
    for h in g.hits:
        ids = find_id_fields(h["json"])
        if not ids:
            continue
        print(f"\n--- {h['url'][:110]}  ({h['size']} bytes)")
        seen = set()
        for i in ids[:8]:
            k = (i["path"], i["value"])
            if k in seen:
                continue
            seen.add(k)
            print(f"    {i['path']} = {i['value']}")
            id_hits[i["key"]] = id_hits.get(i["key"], 0) + 1

    print("\n=== 候选字段出现频次 ===")
    for k, c in sorted(id_hits.items(), key=lambda x: -x[1]):
        print(f"  {k}: {c}")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump([{"url": h["url"], "size": h["size"],
                    "id_fields": find_id_fields(h["json"])} for h in g.hits],
                  f, ensure_ascii=False, indent=2)
    print(f"\n完整报告: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
