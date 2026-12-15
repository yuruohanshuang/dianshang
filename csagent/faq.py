import json
import re

EXTRACT_PROMPT = """你是电商客服知识库整理助手。

从下面的资料中抽取「顾客可能问的问题 + 标准答复」，整理成问答对。

【要求】
1. 每个问题必须是顾客会真实问出口的口语化短句（例如"多久发货""能退吗"）
2. 答案必须**完全来自资料原文**，不要补充、不要推测、不要润色
3. 一个问题可以有多个问法，用 | 分隔
4. 资料里没有的信息，不要编造
5. 只输出 JSON 数组，不要任何解释或 Markdown 代码块

【输出格式】
[
  {"q": "多久发货|几天能发", "a": "现货48小时内发出"},
  {"q": "包邮吗", "a": "满99元包邮"}
]

【资料原文】
"""


def parse_qa(raw: str) -> list[dict] | None:
    """解析 LLM 返回的 JSON，容忍常见的格式偏差。"""
    t = raw.strip()
    if t.startswith("```"):
        t = re.sub(r"^```\w*\n?", "", t)
        t = re.sub(r"\n?```$", "", t)
    # 找到第一个 [ 和最后一个 ]
    i, j = t.find("["), t.rfind("]")
    if i == -1 or j == -1:
        return None
    try:
        data = json.loads(t[i:j + 1])
    except Exception:
        return None
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        q = str(item.get("q") or item.get("question") or "").strip()
        a = str(item.get("a") or item.get("answer") or "").strip()
        if q and a:
            out.append({"q": q, "a": a})
    return out or None


