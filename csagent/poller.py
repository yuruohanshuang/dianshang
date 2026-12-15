"""常驻轮询：持续发现新消息 -> 生成回复 -> 发送 -> 回读。

设计约束（都是踩坑后的结论）：
1. 会话定位一律用 conv_id，昵称只做展示（平台打码导致重名是常态）。
2. 只处理"客户最后发言、客服尚未回复"的会话，天然避免重复回复。
3. 会话列表的预览文本用于初筛，只有疑似有新消息才切换会话，
   避免每轮把所有会话都点一遍。
4. 每轮写 heartbeat，异常写 event；监控页据此判断存活与展示决策流。
5. 发送之间强制间隔，避免触发风控。
6. 任何单会话异常不阻塞其他会话。
"""
from __future__ import annotations

import hashlib
import signal
import sys
import time
import traceback
from dataclasses import dataclass, field

from .agent import Agent
from .kb import KnowledgeBase, RetrievalConfig, load_docs_all
from .pdd import PDDWebChat
from .store import Store


@dataclass
class PollConfig:
    interval: float = 1.0          # 活跃时轮询间隔（秒）
    idle_interval: float = 5.0     # 连续空闲后的间隔（秒），降低请求压力
    idle_after: int = 10           # 连续多少轮无新消息算"空闲"
    send_gap: float = 2.0          # 两次发送最小间隔，防风控
    max_per_cycle: int = 3         # 单轮最多处理几个会话，防爆量
    dry_run: bool = True           # 默认只生成不发送
    max_cycles: int = 0            # 0 = 无限
    settle: float = 0.35           # 切换会话后的稳定等待
    max_attempts: int = 3          # 同一条消息最多处理几次（重试上限）

    def key(self) -> str:
        return (f"i={self.interval}|idle={self.idle_interval}"
                f"|gap={self.send_gap}|max={self.max_per_cycle}"
                f"|dry={int(self.dry_run)}")


@dataclass
class CycleResult:
    cycle: int
    scanned: int = 0
    new_msgs: int = 0
    replied: int = 0
    handoff: int = 0
    errors: int = 0
    notes: list[str] = field(default_factory=list)


def make_idem_key(conv_id: str, agent_count: int, pending_text: str) -> tuple[str, str]:
    """构造幂等键。

    key 组成: conv_id | 已存在的客服消息条数 | 待回复内容哈希

    为什么必须带 agent_count：
      用户可能连发两条相同的"在吗"，文本哈希一样。
      但第二次之前必然多了一条客服回复，agent_count 不同，
      所以不会把第二条真实消息误判为重复而漏回。
    """
    tail = hashlib.sha1(pending_text.encode("utf-8")).hexdigest()[:12]
    return f"{conv_id}|{agent_count}|{tail}", tail


# 纯表情/纯标点等"无内容"消息：仍然要回，但用引导话术，不走 RAG
NON_CONTENT_HINTS = ("[表情]", "[图片]", "[语音]", "[视频]")

GREETING_FALLBACK = "在的，请问有什么可以帮您～"


def is_non_content(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    if any(h in t for h in NON_CONTENT_HINTS):
        return True
    # 只剩标点也算无内容
    return all(not ch.isalnum() and not _is_cjk(ch) for ch in t)


def _is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"


def pending_user_messages(snap, include_non_content: bool = True) -> list[str]:
    """客户最后发言之后、客服还没回的内容。

    include_non_content=True 时，纯表情也会返回（用占位文本），
    避免"客户发表情 -> 永远不回"的情况。
    """
    out: list[str] = []
    for m in reversed(snap.messages):
        if m["role"] == "agent":
            break
        if m["role"] != "user":
            continue
        t = (m.get("text") or "").strip()
        if not t:
            continue
        if is_non_content(t):
            if include_non_content:
                out.append(t)
            continue
        out.append(t)
    return list(reversed(out))


class Poller:
    def __init__(self, agent: Agent, store: Store, channel: PDDWebChat,
                 cfg: PollConfig | None = None):
        self.agent = agent
        self.store = store
        self.ch = channel
        self.cfg = cfg or PollConfig()
        self._stop = False
        self._last_send = 0.0
        # 幂等键持久化在 SQLite，进程重启不会重复回复
        self._seen_this_run: set[str] = set()   # 仅用于同轮内快速去重
        # 按会话缓存真实 msg_id 映射：conv_id -> {content: msg_id}
        self._real_ids: dict[str, dict[str, str]] = {}
        self._real_ids_ok = False

    # ---------------- 生命周期
    def request_stop(self, *_a) -> None:
        self._stop = True
        print("\n收到停止信号，正在退出…")

    def run(self) -> None:
        signal.signal(signal.SIGINT, self.request_stop)
        try:
            signal.signal(signal.SIGTERM, self.request_stop)
        except Exception:
            pass

        print(f"轮询启动  模式={'DRY-RUN' if self.cfg.dry_run else 'SEND'}  "
              f"间隔={self.cfg.interval}s（空闲 {self.cfg.idle_interval}s）"
              f"  单轮上限={self.cfg.max_per_cycle}")
        # 从数据库续接轮次编号：分段长跑时保持单调递增，便于统计
        last = self.store.latest_heartbeat()
        cycle = (last["cycle"] if last else 0)
        print(f"轮次从 {cycle + 1} 续接")
        while not self._stop:
            cycle += 1
            t0 = time.time()
            res = self._one_cycle(cycle)
            dur = (time.time() - t0) * 1000
            self.store.add_heartbeat(cycle, res.scanned, res.new_msgs, res.replied,
                                     res.handoff, res.errors, dur,
                                     note="; ".join(res.notes[:3]))
            print(f"[轮次 {cycle}] 扫描{res.scanned} 新消息{res.new_msgs} "
                  f"回复{res.replied} 转人工{res.handoff} 错误{res.errors} "
                  f"{dur:.0f}ms")
            if self.cfg.max_cycles and cycle >= self.cfg.max_cycles:
                break

            # 自适应间隔：有新消息就保持高频，连续空闲则退避
            if res.new_msgs > 0:
                self._idle_streak = 0
                wait = self.cfg.interval
            else:
                self._idle_streak = getattr(self, "_idle_streak", 0) + 1
                wait = (self.cfg.idle_interval
                        if self._idle_streak >= self.cfg.idle_after
                        else self.cfg.interval)

            # 可中断的 sleep
            end = time.time() + wait
            while time.time() < end and not self._stop:
                time.sleep(0.05)
        print("轮询已停止")

    # ---------------- 单轮
    def _one_cycle(self, cycle: int) -> CycleResult:
        res = CycleResult(cycle=cycle)
        # 每轮重置：这个集合只用于"同一轮内避免重复处理同一会话"，
        # 不清空的话 dry-run 只会在第一轮生效，之后永远显示新消息 0。
        self._seen_this_run.clear()
        try:
            convs = self.ch.list_conversations()
            # 用列表预览做初筛：只有"最后一条像是客户发言"的会话才值得点进去
            convs = [c for c in convs if self._worth_opening(c)]
        except Exception as e:
            res.errors += 1
            res.notes.append(f"列会话失败:{e}")
            self.store.add_event("error", f"列出会话失败: {e}", level="error")
            self.ch.recover()
            return res

        res.scanned = len(convs)

        processed = 0
        for conv in convs:
            if self._stop or processed >= self.cfg.max_per_cycle:
                break
            cid = conv["conv_id"]
            try:
                sw = self.ch.open_conversation(cid)
                if not sw.get("ok"):
                    res.notes.append(f"{cid}切换失败")
                    continue
                # 仅在实际发生了切换时等待页面稳定；已是当前会话则无需等待
                if not sw.get("already_active"):
                    time.sleep(self.cfg.settle)

                snap = self.ch.snapshot()
                if snap.conv_id != cid:
                    res.notes.append(f"{cid}身份不符")
                    continue

                pend = pending_user_messages(snap)
                if not pend:
                    continue
                q = pend[-1]

                # 纯表情/图片：不回 RAG，直接用引导话术
                if is_non_content(q):
                    q = GREETING_FALLBACK

                agent_count = sum(1 for m in snap.messages if m["role"] == "agent")
                # 真实 msg_id：只在确实有待回复时才拉，避免每个会话都付 ~80ms
                if cid not in self._real_ids:
                    try:
                        self._real_ids[cid] = self.ch.try_load_msg_ids(cid) or {}
                        n = len(self._real_ids[cid])
                        if n:
                            self._real_ids_ok = True
                            print(f"    {cid} 接入真实 msg_id: {n} 条")
                        else:
                            err = getattr(self.ch, "msg_id_error", "")
                            print(f"    {cid} 未取到真实 msg_id，回退指纹 {err}")
                    except Exception as e:
                        self._real_ids[cid] = {}
                        print(f"    {cid} 取 msg_id 失败，回退指纹: {str(e)[:60]}")
                real_id = (self._real_ids.get(cid) or {}).get(q.strip()[:120])
                if real_id:
                    key, tail = f"pdd|{real_id}", real_id
                else:
                    key, tail = make_idem_key(cid, agent_count, q)

                if key in self._seen_this_run:
                    continue
                skip, rec = self.store.check_handled(key, self.cfg.max_attempts)
                if skip:
                    reason = ("已处理" if rec and rec["status"] == "done"
                              else f"重试超限({rec['attempts']}次)")
                    res.notes.append(f"{cid}跳过:{reason}")
                    continue

                self._seen_this_run.add(key)
                res.new_msgs += 1
                processed += 1

                self._handle_one(cid, conv.get("name", ""), q, snap, res,
                                 idem_key=key, tail=tail, agent_count=agent_count)
            except Exception as e:
                res.errors += 1
                res.notes.append(f"{cid}异常")
                self.store.add_event("error", f"{cid}: {e}", conv_id=cid, level="error")
                traceback.print_exc()
        return res

    @staticmethod
    def _pending_hint(conv: dict) -> int:
        """给"待回复可能性"打分。

        实测信号优先级：
          1) 平台明确提示（催促/已等待/超时）—— 最强
          2) 最后一条像是客户发言 —— 需要回复
          3) 最后一条是客服发言 —— 大概率无需切入
        """
        p = conv.get("preview") or ""
        score = 0
        if "催促" in p:
            score += 4
        if "已等待" in p:
            score += 4
        if "超时" in p:
            score += 3
        if "未读" in p:
            score += 2
        # 最后一条不是客服发的 -> 很可能是客户在等
        if not conv.get("last_from_cs"):
            score += 3
        if conv.get("active"):
            score += 1
        return score

    @classmethod
    def _worth_opening(cls, conv: dict, threshold: int = 3) -> bool:
        """低于阈值跳过。

        注意：阈值为 3 意味着"最后一条是客服发言且无催促信号"才跳过。
        客户发表情、发短句都会因为 last_from_cs=False 而获得 3 分，必须切入。
        """
        return cls._pending_hint(conv) >= threshold

    def _handle_one(self, cid: str, nick: str, question: str, snap,
                    res: CycleResult, idem_key: str = "", tail: str = "",
                    agent_count: int = 0) -> None:
        r = self.agent.reply(question)
        self.store.add_decision(
            msg_id=f"poll-{cid}-{hash(question) & 0xFFFFFFFF:x}",
            session_id=cid, intent=r.intent, confidence=r.confidence,
            handoff=r.handoff, handoff_reason=r.handoff_reason,
            signal=float(r.trace.get("signal") or 0.0),
            grounding=float(r.trace.get("grounding") or 0.0),
            latency_ms=0.0,
            method=str(r.trace.get("method") or ""),
        )

        if r.handoff:
            res.handoff += 1
            if idem_key:
                self.store.mark_handled(idem_key, cid, tail, agent_count,
                                        r.text, True, "done")
            self.store.add_event("handoff",
                                 f"[{nick}] {question[:40]} → 转人工({r.handoff_reason})",
                                 session_id=cid, conv_id=cid)
            print(f"    {cid} 转人工: {r.handoff_reason}")
            return

        if self.cfg.dry_run:
            # dry-run 不写 handled：否则正式发送时会被误判成"已处理"
            self.store.add_event("skip", f"[{nick}] {question[:40]} → dry-run 未发送",
                                 session_id=cid, conv_id=cid)
            print(f"    {cid} dry-run: {r.text[:50]}")
            return

        # 限速
        gap = time.time() - self._last_send
        if gap < self.cfg.send_gap:
            time.sleep(self.cfg.send_gap - gap)

        n_before = len(snap.messages)
        sres = self.ch.send(cid, r.text, expect_conv_id=cid)
        self._last_send = time.time()
        if not sres.get("ok"):
            res.errors += 1
            if idem_key:
                self.store.mark_handled(idem_key, cid, tail, agent_count,
                                        r.text, False, "failed")
            self.store.add_event("error", f"{cid} 发送失败: {sres.get('error')}",
                                 conv_id=cid, level="error")
            return

        v = self.ch.verify_sent(r.text, n_before, timeout=5)
        if v.get("verified"):
            res.replied += 1
            if idem_key:
                self.store.mark_handled(idem_key, cid, tail, agent_count,
                                        r.text, False, "done")
            self.store.add_outbox(cid, r.text, kind="answer")
            self.store.add_event("reply", f"[{nick}] {question[:30]} → {r.text[:40]}",
                                 session_id=cid, conv_id=cid)
            print(f"    {cid} 已发送并回读确认: {r.text[:50]}")
        else:
            res.errors += 1
            if idem_key:
                self.store.mark_handled(idem_key, cid, tail, agent_count,
                                        r.text, False, "failed")
            self.store.add_event("error", f"{cid} 回读失败: {v.get('reason')}",
                                 conv_id=cid, level="error")
