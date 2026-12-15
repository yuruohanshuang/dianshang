"""LLM 配置自检：填完 .env 后跑这个，确认能真正连通。

用法：
    python tools/check_llm_config.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from csagent.generator import LLMGenerator
from csagent.embedder import get_embedder
from csagent.kb import KnowledgeBase, RetrievalConfig, load_docs_all
from csagent.llm import LLMClient


def main() -> int:
    c = LLMClient()
    print("=" * 60)
    print("LLM 配置")
    print("=" * 60)
    print(f"  API key : {'已配置 (' + c.api_key[:8] + '…)' if c.api_key else '未配置'}")
    print(f"  Base URL: {c.base_url}")
    print(f"  Model   : {c.model}")
    print(f"  可用    : {c.available}")
    print()

    if not c.available:
        print("未配置 LLM_API_KEY，系统会使用抽取式生成（功能正常，话术偏生硬）。")
        print("配置方法：复制 .env.example 为 .env，填入 key 后重试。")
        return 0

    print("=" * 60)
    print("连通性测试")
    print("=" * 60)
    r = c.chat([{"role": "user", "content": "只回复两个字：正常"}],
               temperature=0.0, max_tokens=16)
    if not r.ok:
        print(f"  ✗ 调用失败: {r.error}")
        print()
        print("常见原因：")
        print("  1. API key 错误或已过期")
        print("  ）2. Base URL 不对（多数服务不以 /v1 结尾时要自己加）")
        print("  3. 网络不通 / 需要代理")
        print("  4. 模型名不存在")
        return 1
    print(f"  ✓ 连通正常，模型回复: {r.text[:40]}")
    print(f"  tokens: prompt={r.prompt_tokens} completion={r.completion_tokens}")
    print()

    print("=" * 60)
    print("端到端生成测试（走完整 RAG 链路）")
    print("=" * 60)
    emb, _k, _d = get_embedder()
    kb = KnowledgeBase(load_docs_all(), embedder=emb)
    gen = LLMGenerator(c)
    agent_cls = __import__("csagent.agent", fromlist=["Agent"]).Agent
    agent = agent_cls(kb, RetrievalConfig(), generator=gen)

    for q in ["多久发货", "我165cm 55kg 想穿宽松一点", "支持七天无理由退货吗"]:
        r = agent.reply(q)
        print(f"\n顾客: {q}")
        print(f"  方式: {r.trace.get('method')}  意图: {r.intent}  "
              f"置信度: {r.confidence:.2f}  {'转人工' if r.handoff else '自动回复'}")
        print(f"  回复: {r.text}")

    print()
    print("=" * 60)
    print(f"本次统计: 调用 {c.stats['calls']} 次，错误 {c.stats['errors']} 次，"
          f"tokens {c.stats['prompt_tokens']}+{c.stats['completion_tokens']}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
