"""输出护栏：防止编造和过度承诺。

对应痛点 7（承诺口径不统一引发纠纷）和痛点 8（答错活动规则）。

三类检查：
1. 编造数字   —— 回复里的价格/时效必须能在证据中找到（最容易被忽略，也最危险）
2. 绝对化用语 —— "保证""100%""永久"等
3. 站外导流   —— 加微信、私下转账

关键细节："100%" 出现在"100% 精梳棉"里是合法事实，
不能无脑拦。必须结合上下文判断。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .kb import Chunk
from .text import normalize

# 绝对化承诺（出现即拦）
OVER_PROMISE = [
    "绝对", "一定能", "保证能", "包退包换", "永久有效", "终身", "绝不",
    "最快", "当天必到", "无条件退", "假一赔十", "假一赔百", "永不",
    "最便宜", "全网最低", "第一品牌",
]

# "100%"只有在承诺语境里才算违规；成分/纯度描述是合法事实
_ABS_PATTERNS = [
    r"(?:百分之百|100\s*%)\s*(?:保证|有效|能|可以|不会|正品|退款|退货|解决|放心|满意)",
    r"(?:保证|承诺)\s*(?:退款|退换|到货|赔偿|最低价)",
]

OFF_PLATFORM = ["加微信", "加v", "加qq", "支付宝转账", "私下交易", "微信支付", "银行卡转账"]

# 数字抽取：价格与时效必须与证据核对
_PRICE_RE = re.compile(r"(?:¥|￥)?\s*(\d+(?:\.\d+)?)\s*(?:元|块)")
# 支持区间：45-50kg 要同时产出 45kg 和 50kg，否则"45kg"会被误判成编造
_UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?)(?:\s*[-~到]\s*(\d+(?:\.\d+)?))?\s*"
    r"(天|日|小时|个工作日|cm|厘米|kg|公斤|克|g|ml|折|%|码)")


@dataclass
class GuardResult:
    ok: bool
    text: str
    violations: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    grounding: float = 0.0

    def to_dict(self) -> dict:
        return {"ok": self.ok, "violations": list(self.violations),
                "unsupported": list(self.unsupported)}


def _numbers(text: str) -> set[str]:
    t = normalize(text)
    out = {m.group(1) + "元" for m in _PRICE_RE.finditer(t)}
    for m in _UNIT_RE.finditer(t):
        unit = m.group(3)
        out.add(f"{m.group(1)}{unit}")
        if m.group(2):                       # 区间：两端都要算合法
            out.add(f"{m.group(2)}{unit}")
        # 同时记裸数字，容忍"最小 45"这类写法
        out.add(m.group(1))
        if m.group(2):
            out.add(m.group(2))
    return out


def _evidence_numbers(chunks: list[Chunk]) -> set[str]:
    ev = " ".join(c.text for c in chunks)
    return _numbers(ev)


def _strip_question(chunk: Chunk) -> str:
    """取答案正文，去掉 Q 行，避免把问题里的数字当成答案乱回。"""
    t = chunk.text
    if chunk.question and t.startswith(chunk.question):
        t = t[len(chunk.question):].strip()
    return t


GROUNDING_MIN = 0.35   # 答案实词被证据覆盖的最低比例


def grounding(answer: str, chunks: list[Chunk]) -> float:
    """答案里的实词有多少能在证据中找到。

    仅核对数字是不够的：「质量问题我们承担运费」一个数字都没有，
    但在发货证据下完��没有依据。这一层挡的就是这种跨主题作答。
    """
    from .text import tokenize
    if not answer or not chunks:
        return 0.0
    a = set(tokenize(answer))
    if not a:
        return 1.0
    ev: set[str] = set()
    for c in chunks:
        ev |= set(tokenize(c.text))
    return len(a & ev) / len(a)


def check(text: str, chunks: list[Chunk], strict: bool = True,
          min_grounding: float = GROUNDING_MIN,
          trusted_numbers: set[str] | None = None) -> GuardResult:
    """trusted_numbers: 来自客户原话的数字（身高体重等）。

    这些数字合法性来自"客户自己说的"，不是来自知识库。
    不把它们排除掉，正确复述客户身高体重会被误判成编造。
    """
    t = normalize(text)
    violations: list[str] = []

    for w in OVER_PROMISE:
        if w in t:
            violations.append(f"过度承诺:{w}")
    for pat in _ABS_PATTERNS:
        if re.search(pat, t):
            violations.append("过度承诺:绝对化百分比/保证")
    for w in OFF_PLATFORM:
        if w in t:
            violations.append(f"站外导流:{w}")

    unsupported: list[str] = []
    ev_nums = _evidence_numbers(chunks)
    trusted = trusted_numbers or set()
    for n in _numbers(text):
        if n in ev_nums or n in trusted:
            continue
        unsupported.append(n)
    if unsupported:
        violations.append("疑似编造数字:" + ",".join(sorted(unsupported)[:5]))

    g = grounding(text, chunks)
    if g < min_grounding:
        violations.append(f"证据支持不足(grounding={g:.2f})")

    if violations and strict:
        # 降级：只回证据原文，不加任何加工
        fallback = _strip_question(chunks[0]) if chunks else ""
        return GuardResult(ok=False, text=fallback, violations=violations,
                           unsupported=unsupported, grounding=g)
    return GuardResult(ok=True, text=text, violations=violations,
                       unsupported=unsupported, grounding=g)
