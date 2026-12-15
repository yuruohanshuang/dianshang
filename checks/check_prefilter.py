"""会话初筛自检：用列表预览判断是否需要切入，避免每轮全量切换。

背景：每轮把所有会话切一遍约 2 秒，是首响时长的最大浪费。
实测预览里有明确信号：
  "消费者催促您，请尽快回复！" / "已等待 N 分钟" / "N 秒后超时"  -> 待回复
  最后一条是客服自己发的                                            -> 无需切入
"""
from __future__ import annotations

import sys

from csagent.poller import Poller, is_non_content, pending_user_messages


def conv(preview: str, active: bool = False, cid: str = "x",
         last_from_cs: bool = False) -> dict:
    return {"conv_id": cid, "name": "n", "active": active,
            "preview": preview, "last_from_cs": last_from_cs}


def main() -> int:
    results = []

    def ck(n, ok, d=""):
        results.append((n, ok, d))

    cases = [
        ("催促 -> 必须切入",
         conv("** 消费者催促您，请尽快回复！ 14:59 已等待3分钟", last_from_cs=False), True),
        ("已等待 -> 必须切入",
         conv("** 多久发货 14:55 已等待2分钟", last_from_cs=False), True),
        ("超时 -> 必须切入",
         conv("** 在吗 14:55 158秒后超时", last_from_cs=False), True),
        # 关键回归：客户发表情也必须切入（之前被漏掉）
        ("客户发表情 -> 必须切入",
         conv("绘** [动画表情] 16:21", last_from_cs=False), True),
        ("客服长回复 -> 跳过",
         conv("** 现货商品付款后48小时内发出，节假日顺延 16:37", last_from_cs=True), False),
        ("客服短回复 -> 跳过",
         conv("** 在的，请问有什么可以帮您～ 14:37", last_from_cs=True), False),
    ]
    for name, c, expect in cases:
        got = Poller._worth_opening(c)
        ck(name, got == expect, f"hint={Poller._pending_hint(c)}")

    # 打分单调性：明确待回复 > 已回复
    pend = conv("** 消费者催促您 14:59 已等待3分钟", last_from_cs=False)
    done = conv("** 现货商品付款后48小时内发出 14:37", last_from_cs=True)
    ck("待回复分数高于已回复",
       Poller._pending_hint(pend) > Poller._pending_hint(done),
       f"{Poller._pending_hint(pend)} vs {Poller._pending_hint(done)}")

    # 空预览不崩
    ck("空预览不崩溃", isinstance(Poller._pending_hint(conv("")), int))

    # 无内容消息判定
    ck("表情判为无内容", is_non_content("[表情]"))
    ck("纯标点判为无内容", is_non_content("。。。"))
    ck("emoji 判为无内容", is_non_content("😀"))
    ck("正常文字不是无内容", not is_non_content("在吗"))
    ck("英文不是无内容", not is_non_content("hello"))

    # 表情也要进待回复队列（否则客户发表情永远没人理）
    class Snap:
        messages = [
            {"role": "user", "text": "在吗"},
            {"role": "agent", "text": "在的"},
            {"role": "user", "text": "[表情]"},
        ]
    ck("表情进入待回复", pending_user_messages(Snap()) == ["[表情]"],
       str(pending_user_messages(Snap())))

    # 客服已回复则无待回复
    class Snap2:
        messages = [
            {"role": "user", "text": "在吗"},
            {"role": "agent", "text": "在的"},
        ]
    ck("客服已回复则无待回复", pending_user_messages(Snap2()) == [])

    fails = 0
    for n, ok, d in results:
        fails += 0 if ok else 1
        print(f"[{'PASS' if ok else 'FAIL'}] {n}" + (f"  ({d})" if d and not ok else ""))
    print(f"\n{len(results)-fails}/{len(results)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
