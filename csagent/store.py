"""持久化：消息表以 msg_id 为主键，这是幂等能力的物理基础。

刻意不做的事：
- 不按文本内容判重（用户真可能连发两条一样的）
- 不吞异常（插入失败要能分辨"重复"和"真的写坏了"）
"""
from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass

from .contract import Message, Role, MsgType

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  msg_id      TEXT PRIMARY KEY,
  session_id  TEXT NOT NULL,
  content     TEXT NOT NULL,
  ts          REAL NOT NULL,
  sender_type TEXT NOT NULL,
  msg_type    TEXT NOT NULL,
  recv_ts     REAL NOT NULL,
  user_id     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_msg_session ON messages(session_id, recv_ts);
CREATE TABLE IF NOT EXISTS sessions (
  session_id  TEXT PRIMARY KEY,
  auto_reply  INTEGER NOT NULL DEFAULT 1,
  takeover_by TEXT,
  takeover_ts REAL,
  turn        INTEGER NOT NULL DEFAULT 0,
  last_ts     REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS decisions (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  msg_id      TEXT NOT NULL,
  session_id  TEXT NOT NULL,
  intent      TEXT NOT NULL,
  confidence  REAL NOT NULL,
  handoff     INTEGER NOT NULL,
  handoff_reason TEXT,
  signal      REAL NOT NULL DEFAULT 0,
  grounding   REAL NOT NULL DEFAULT 0,
  latency_ms  REAL NOT NULL DEFAULT 0,
  answer_ts   REAL NOT NULL,
  method      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_dec_session ON decisions(session_id, answer_ts);
CREATE TABLE IF NOT EXISTS outbox (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id  TEXT NOT NULL,
  text        TEXT NOT NULL,
  ts          REAL NOT NULL,
  kind        TEXT NOT NULL DEFAULT 'answer'
);
-- 轮询心跳：监控页据此判断"还活着"
CREATE TABLE IF NOT EXISTS heartbeat (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  ts          REAL NOT NULL,
  cycle       INTEGER NOT NULL,
  scanned     INTEGER NOT NULL DEFAULT 0,
  new_msgs    INTEGER NOT NULL DEFAULT 0,
  replied     INTEGER NOT NULL DEFAULT 0,
  handoff     INTEGER NOT NULL DEFAULT 0,
  errors      INTEGER NOT NULL DEFAULT 0,
  duration_ms REAL NOT NULL DEFAULT 0,
  note        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_hb_ts ON heartbeat(ts);
-- 幂等：记录"这条待回复内容已经处理过"
-- key = conv_id | 客服消息条数 | 待回复内容哈希
-- 为什么要带"客服消息条数"：
--   用户可能连发两条相同的"在吗"，文本哈希相同；
--   但两次之间必然多了一条客服回复，客服消息条数不同 -> key 不同 -> 会被再次处理。
--   只用文本哈希会把第二条真实消息误判成重复而漏回。
CREATE TABLE IF NOT EXISTS handled (
  key         TEXT PRIMARY KEY,
  conv_id     TEXT NOT NULL,
  tail_hash   TEXT NOT NULL,
  agent_count INTEGER NOT NULL,
  reply_text  TEXT NOT NULL DEFAULT '',
  handoff     INTEGER NOT NULL DEFAULT 0,
  status      TEXT NOT NULL DEFAULT 'done',   -- done | failed
  attempts    INTEGER NOT NULL DEFAULT 0,
  first_ts    REAL NOT NULL,
  updated_ts  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_handled_conv ON handled(conv_id, updated_ts);
-- 事件流：监控页的实时决策列表
CREATE TABLE IF NOT EXISTS events (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  ts          REAL NOT NULL,
  level       TEXT NOT NULL DEFAULT 'info',   -- info | warn | error
  session_id  TEXT NOT NULL DEFAULT '',
  conv_id     TEXT NOT NULL DEFAULT '',
  kind        TEXT NOT NULL DEFAULT '',       -- reply | handoff | skip | error | takeover
  detail      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ev_ts ON events(ts);
"""


class DuplicateMessage(Exception):
    """msg_id 已存在 —— 这是正常的幂等命中，不是错误。"""


@dataclass
class SessionState:
    session_id: str
    auto_reply: bool = True
    takeover_by: str | None = None
    turn: int = 0


class Store:
    def __init__(self, path: str = "data/agent.db"):
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        # 沙箱/机械盘上 fsync 极慢，WAL + NORMAL 把单次写从 ~60ms 降到 ~0.1ms
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        """给旧库补新增列。SQLite 不支持 IF NOT EXISTS 加列，只能查后再加。"""
        migrations = [
            ("decisions", "method", "TEXT NOT NULL DEFAULT ''"),
        ]
        for table, col, decl in migrations:
            cols = {r["name"] for r in
                    self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if col not in cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")

    # ---------------- messages
    def insert_message(self, m: Message) -> None:
        """主键冲突即重复。用异常显式区分，避免"静默吞掉"掩盖真实写入失败。"""
        try:
            self.conn.execute(
                "INSERT INTO messages(msg_id,session_id,content,ts,sender_type,msg_type,recv_ts,user_id)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (m.msg_id, m.session_id, m.content, m.ts, m.sender_type.value,
                 m.msg_type.value, m.recv_ts, m.user_id),
            )
            self.conn.commit()
        except sqlite3.IntegrityError as e:
            if "UNIQUE" in str(e).upper() or "PRIMARY" in str(e).upper():
                raise DuplicateMessage(m.msg_id) from e
            raise

    def has_message(self, msg_id: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM messages WHERE msg_id=?", (msg_id,)).fetchone() is not None

    def history(self, session_id: str, limit: int = 20) -> list[Message]:
        rows = self.conn.execute(
            "SELECT * FROM messages WHERE session_id=? ORDER BY recv_ts DESC, rowid DESC LIMIT ?",
            (session_id, limit)).fetchall()
        return [Message(session_id=r["session_id"], msg_id=r["msg_id"], content=r["content"],
                        ts=r["ts"], sender_type=Role(r["sender_type"]),
                        msg_type=MsgType(r["msg_type"]), recv_ts=r["recv_ts"],
                        user_id=r["user_id"]) for r in reversed(rows)]

    # ---------------- sessions
    def session(self, session_id: str) -> SessionState:
        r = self.conn.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if not r:
            return SessionState(session_id=session_id)
        return SessionState(session_id=r["session_id"], auto_reply=bool(r["auto_reply"]),
                            takeover_by=r["takeover_by"], turn=r["turn"])

    def save_session(self, s: SessionState, last_ts: float | None = None) -> None:
        self.conn.execute(
            "INSERT INTO sessions(session_id,auto_reply,takeover_by,turn,last_ts) VALUES(?,?,?,?,?)"
            " ON CONFLICT(session_id) DO UPDATE SET auto_reply=excluded.auto_reply,"
            " takeover_by=excluded.takeover_by, turn=excluded.turn, last_ts=excluded.last_ts",
            (s.session_id, int(s.auto_reply), s.takeover_by, s.turn,
             last_ts if last_ts is not None else time.time()))
        self.conn.commit()

    def takeover(self, session_id: str, by: str) -> None:
        """人工介入：永久关闭该会话的自动回复。"""
        self.conn.execute(
            "UPDATE sessions SET auto_reply=0, takeover_by=?, takeover_ts=? WHERE session_id=?",
            (by, time.time(), session_id))
        self.conn.commit()

    # ---------------- decisions（指标从这里算）
    def add_decision(self, msg_id: str, session_id: str, intent: str, confidence: float,
                     handoff: bool, handoff_reason: str | None, signal: float,
                     grounding: float, latency_ms: float, method: str = "") -> None:
        self.conn.execute(
            "INSERT INTO decisions(msg_id,session_id,intent,confidence,handoff,"
            "handoff_reason,signal,grounding,latency_ms,answer_ts,method) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (msg_id, session_id, intent, confidence, int(handoff), handoff_reason,
             signal, grounding, latency_ms, time.time(), method))
        self.conn.commit()

    def decisions(self, session_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM decisions"
        params: tuple = ()
        if session_id:
            sql += " WHERE session_id=?"
            params = (session_id,)
        sql += " ORDER BY id"
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    # ---------------- outbox（假渠道用它断言"发了什么"）
    def add_outbox(self, session_id: str, text: str, kind: str = "answer") -> int:
        cur = self.conn.execute(
            "INSERT INTO outbox(session_id,text,ts,kind) VALUES(?,?,?,?)",
            (session_id, text, time.time(), kind))
        self.conn.commit()
        return cur.lastrowid

    def outbox(self, session_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM outbox"
        params: tuple = ()
        if session_id:
            sql += " WHERE session_id=?"
            params = (session_id,)
        sql += " ORDER BY id"
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    # ---------------- 幂等
    def check_handled(self, key: str, max_attempts: int = 3) -> tuple[bool, dict | None]:
        """返回 (是否应跳过, 记录)。

        跳过条件：已成功处理过；或失败次数已达上限。
        """
        r = self.conn.execute("SELECT * FROM handled WHERE key=?", (key,)).fetchone()
        if not r:
            return False, None
        rec = dict(r)
        if rec["status"] == "done":
            return True, rec
        if rec["attempts"] >= max_attempts:
            return True, rec   # 已达重试上限，放弃
        return False, rec

    def mark_handled(self, key: str, conv_id: str, tail_hash: str,
                     agent_count: int, reply_text: str, handoff: bool,
                     status: str = "done") -> None:
        now = time.time()
        self.conn.execute(
            "INSERT INTO handled(key,conv_id,tail_hash,agent_count,reply_text,handoff,"
            "status,attempts,first_ts,updated_ts) VALUES(?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET "
            "reply_text=excluded.reply_text, handoff=excluded.handoff, "
            "status=excluded.status, attempts=handled.attempts+1, "
            "updated_ts=excluded.updated_ts",
            (key, conv_id, tail_hash, agent_count, reply_text[:500], int(handoff),
             status, 1, now, now))
        self.conn.commit()

    def handled_stats(self) -> dict:
        r = self.conn.execute(
            "SELECT COUNT(*) c, SUM(handoff) h FROM handled").fetchone()
        return {"total": r["c"] or 0, "handoff": r["h"] or 0}

    # ---------------- 运行时状态（监控页数据源）
    def add_heartbeat(self, cycle: int, scanned: int, new_msgs: int, replied: int,
                      handoff: int, errors: int, duration_ms: float,
                      note: str = "") -> None:
        self.conn.execute(
            "INSERT INTO heartbeat(ts,cycle,scanned,new_msgs,replied,handoff,errors,"
            "duration_ms,note) VALUES(?,?,?,?,?,?,?,?,?)",
            (time.time(), cycle, scanned, new_msgs, replied, handoff, errors,
             duration_ms, note))
        self.conn.commit()

    def latest_heartbeat(self) -> dict | None:
        r = self.conn.execute(
            "SELECT * FROM heartbeat ORDER BY id DESC LIMIT 1").fetchone()
        return dict(r) if r else None

    def heartbeats(self, limit: int = 60) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM heartbeat ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def add_event(self, kind: str, detail: str, session_id: str = "",
                  conv_id: str = "", level: str = "info") -> None:
        self.conn.execute(
            "INSERT INTO events(ts,level,session_id,conv_id,kind,detail) "
            "VALUES(?,?,?,?,?,?)",
            (time.time(), level, session_id, conv_id, kind, detail[:500]))
        self.conn.commit()

    def events(self, limit: int = 100, since_id: int = 0) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM events WHERE id > ? ORDER BY id DESC LIMIT ?",
            (since_id, limit)).fetchall()
        return [dict(r) for r in rows]

    def rows(self, sql: str, params: tuple = ()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def close(self) -> None:
        self.conn.close()
