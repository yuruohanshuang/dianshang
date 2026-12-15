"""端到端：遍历会话 -> 按稳定 ID 切换 -> 读消息 -> Agent -> 发送 -> 回读。

会话定位规则（重要）：
  平台把客户昵称打码成 "**"/"绘**"，重名是常态，昵称绝不能当主键。
  唯一可靠标识是 data-random 的数字前缀（实测刷新后不变）。
  所有定位、校验、去重一律用 conv_id。
"""
from __future__ import annotations

import argparse
import sys
import time

sys.path.insert(0, ".")
from csagent.agent import Agent, Policy
from csagent.generator import LLMGenerator
from csagent.embedder import get_embedder
from csagent.kb import KnowledgeBase, RetrievalConfig, load_docs_all
from csagent.llm import LLMClient
from csagent.pdd import PDDWebChat


def pending_user_messages(snap) -> list[str]:
    out: list[str] = []
    for m in reversed(snap.messages):
        if m["role"] == "agent":
            break
        if m["role"] == "user" and m["text"] and m["text"] != "[表情]":
            out.append(m["text"])
    return list(reversed(out))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--conv-id", default=None, help="只处理指定会话 ID")
    ap.add_argument("--port", type=int, default=9222)
    args = ap.parse_args()

    emb, _k, _d = get_embedder()
    kb = KnowledgeBase(load_docs_all(), embedder=emb)
    llm = LLMClient()
    gen = LLMGenerator(llm) if llm.available else None
    agent = Agent(kb, RetrievalConfig(), Policy(), generator=gen)
    ch = PDDWebChat()
    ch.connect(port=args.port)

    convs = ch.list_conversations()
    if args.conv_id:
        convs = [c for c in convs if c["conv_id"] == args.conv_id]
    convs = convs[: args.limit]

    print(f"待检查会话 {len(convs)} 个")
    for c in convs:
        print(f"  - {c['conv_id']}  昵称={c['name']}")
    print()

    for conv in convs:
        cid, nick = conv["conv_id"], conv["name"]
        print("=" * 64)
        print(f"会话 {cid}  昵称={nick}")

        sw = ch.open_conversation(cid)
        if not sw.get("ok"):
            print(f"  切换失败 {sw}，跳过（绝不能对当前会话硬发）")
            continue

        snap = ch.snapshot()
        if snap.conv_id != cid:
            print(f"  身份复核失败: 期望 {cid} 实际 {snap.conv_id}，跳过")
            continue

        pend = pending_user_messages(snap)
        if not pend:
            print("  无待回复")
            continue

        q = pend[-1]
        r = agent.reply(q)
        print(f"  客户: {q[:60]}")
        print(f"  意图 {r.intent} conf={r.confidence:.2f} "
              f"{'→ 转人工' if r.handoff else '→ 自动回复'}")
        if r.handoff_reason:
            print(f"  原因: {r.handoff_reason}")
        print(f"  回复: {r.text[:110]}")

        if r.handoff:
            print("  → 转人工，不发送")
            continue
        if not args.send:
            print("  → dry-run")
            continue

        n_before = len(snap.messages)
        res = ch.send(cid, r.text, expect_conv_id=cid)
        print(f"  发送: { {k: v for k, v in res.items() if k != 'text'} }")
        if res.get("ok"):
            time.sleep(0.5)
            print(f"  回读: {ch.verify_sent(r.text, n_before, timeout=6)}")
        time.sleep(0.3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
