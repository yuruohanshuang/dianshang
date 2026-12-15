"""常驻轮询入口。

用法:
  python tools/poll.py                 # dry-run，默认 4 秒一轮
  python tools/poll.py --send          # 真实发送
  python tools/poll.py --cycles 3      # 只跑 3 轮（调试用）
  python tools/poll.py --interval 5 --max 2
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from csagent.agent import Agent
from csagent.embedder import get_embedder
from csagent.generator import LLMGenerator
from csagent.kb import KnowledgeBase, RetrievalConfig, load_docs_all
from csagent.llm import LLMClient
from csagent.pdd import PDDWebChat
from csagent.poller import PollConfig, Poller
from csagent.store import Store


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true", help="真实发送（默认 dry-run）")
    ap.add_argument("--interval", type=float, default=1.0,
                    help="活跃时轮询间隔（秒）")
    ap.add_argument("--idle-interval", type=float, default=5.0,
                    help="连续空闲后的间隔（秒）")
    ap.add_argument("--gap", type=float, default=2.0, help="两次发送最小间隔")
    ap.add_argument("--max", type=int, default=3, help="单轮最多处理会话数")
    ap.add_argument("--cycles", type=int, default=0, help="0=无限")
    ap.add_argument("--db", default="data/agent.db")
    ap.add_argument("--port", type=int, default=9222)
    args = ap.parse_args()

    emb, kind, detail = get_embedder()
    print(f"向量方案: {kind} ({detail})")
    kb = KnowledgeBase(load_docs_all(), embedder=emb)
    llm = LLMClient()
    gen = LLMGenerator(llm) if llm.available else None
    if gen:
        print(f"LLM 已启用: {llm.model} @ {llm.base_url}")
    else:
        print("未配置 LLM_API_KEY，使用抽取式生成")
    agent = Agent(kb, RetrievalConfig(), generator=gen)
    store = Store(args.db)
    ch = PDDWebChat()
    try:
        ch.connect(port=args.port)
    except Exception as e:
        print(f"无法连接浏览器调试端口 127.0.0.1:{args.port}")
        print(f"  原因: {str(e)[:100]}")
        print("")
        print("请先运行 probe\\launch_chrome.bat 启动带调试端口的 Chrome，")
        print("登录拼多多商家后台，并打开「网页版客服平台」，然后重试。")
        return 2

    cfg = PollConfig(interval=args.interval, idle_interval=args.idle_interval,
                     send_gap=args.gap, max_per_cycle=args.max,
                     dry_run=not args.send, max_cycles=args.cycles)
    store.add_event("start", f"轮询启动 {cfg.key()}", level="info")
    try:
        Poller(agent, store, ch, cfg).run()
    finally:
        store.add_event("stop", "轮询停止", level="info")
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
