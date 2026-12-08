"""仓储模式（Repository Pattern）：把 SQL 细节封装起来。

上层（记忆模块、审查、可观测）只调用这里的方法，不直接写 SQL。
好处：换数据库（如 PostgreSQL）只需重写本层，业务代码零改动。
这是面试时能讲的"可扩展架构设计"的实证。
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

from .database import Database


class PreferenceRepository:
    """用户偏好仓储（替代原 JSON 文件）。"""

    def __init__(self, db: Database):
        self.db = db

    def set(self, user_id: str, domain: str, key: str, value: Any) -> None:
        self.db.execute(
            """INSERT INTO preferences (user_id, domain, pref_key, pref_value, updated_at)
               VALUES (?,?,?,?,?)
               ON CONFLICT(user_id, domain, pref_key)
               DO UPDATE SET pref_value=excluded.pref_value, updated_at=excluded.updated_at""",
            (user_id, domain, key, json.dumps(value, ensure_ascii=False), time.time()),
        )

    def get(self, user_id: str, domain: str, key: str, default: Any = None) -> Any:
        rows = self.db.query(
            "SELECT pref_value FROM preferences WHERE user_id=? AND domain=? AND pref_key=?",
            (user_id, domain, key),
        )
        if not rows:
            return default
        try:
            return json.loads(rows[0]["pref_value"])
        except Exception:
            return default

    def all_for_user(self, user_id: str) -> Dict[str, Dict[str, Any]]:
        rows = self.db.query(
            "SELECT domain, pref_key, pref_value FROM preferences WHERE user_id=?",
            (user_id,),
        )
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            try:
                out.setdefault(r["domain"], {})[r["pref_key"]] = json.loads(r["pref_value"])
            except Exception:
                pass
        return out


class AuditRepository:
    """审计日志仓储：append-only（只写不改），合规追溯的核心。"""

    def __init__(self, db: Database):
        self.db = db

    def record(self, user_id: str, user_input: str, action: Optional[str],
               verdict: str, executed: bool, reason: str = "") -> None:
        self.db.execute(
            """INSERT INTO audit_log (user_id, ts, user_input, action, verdict, executed, reason)
               VALUES (?,?,?,?,?,?,?)""",
            (user_id, time.time(), user_input, action, verdict, 1 if executed else 0, reason),
        )

    def query(self, user_id: Optional[str] = None, verdict: Optional[str] = None,
              since: Optional[float] = None, limit: int = 100) -> List[dict]:
        sql = "SELECT * FROM audit_log WHERE 1=1"
        params: List[Any] = []
        if user_id:
            sql += " AND user_id=?"; params.append(user_id)
        if verdict:
            sql += " AND verdict=?"; params.append(verdict)
        if since:
            sql += " AND ts>=?"; params.append(since)
        sql += " ORDER BY ts DESC LIMIT ?"; params.append(limit)
        return [dict(r) for r in self.db.query(sql, tuple(params))]

    def count_by_verdict(self) -> Dict[str, int]:
        rows = self.db.query("SELECT verdict, COUNT(*) c FROM audit_log GROUP BY verdict")
        return {r["verdict"]: r["c"] for r in rows}


class HistoryRepository:
    """请求历史仓储（替代内存 trace，可长期回溯）。"""

    def __init__(self, db: Database):
        self.db = db

    def save(self, trace: dict, user_id: str = "default",
             thread_id: Optional[str] = None, checkpoint: Optional[dict] = None) -> None:
        self.db.execute(
            """INSERT OR REPLACE INTO request_history
               (trace_id, user_id, ts, user_input, scene, verdict, final_status, total_ms,
                spans_json, thread_id, checkpoint_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (trace["trace_id"], user_id, trace["started_at"], trace["user_input"],
             trace.get("scene"), trace.get("verdict"), trace["final_status"],
             trace["total_ms"], json.dumps(trace["spans"], ensure_ascii=False),
             thread_id, json.dumps(checkpoint, ensure_ascii=False) if checkpoint else None),
        )

    def recent(self, user_id: Optional[str] = None, n: int = 50) -> List[dict]:
        if user_id:
            rows = self.db.query(
                "SELECT * FROM request_history WHERE user_id=? ORDER BY ts DESC LIMIT ?",
                (user_id, n))
        else:
            rows = self.db.query(
                "SELECT * FROM request_history ORDER BY ts DESC LIMIT ?", (n,))
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["spans"] = json.loads(d.pop("spans_json"))
            except Exception:
                d["spans"] = []
            try:
                d["checkpoint"] = json.loads(d.pop("checkpoint_json")) if d.get("checkpoint_json") else None
            except Exception:
                d["checkpoint"] = None
            out.append(d)
        return out


class DeviceRepository:
    """设备目录仓储（v1.5.0）：把注册表样例持久化到 devices 表。

    演示阶段内存目录为默认来源；本仓储提供落盘与回溯能力，切换真实
    设备目录时查询接口保持不变。
    """

    def __init__(self, db: Database):
        self.db = db

    def upsert(self, record: dict) -> None:
        self.db.execute(
            """INSERT INTO devices
               (device_id, brand, room, category, capabilities, state_json, adapter, updated_at)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(device_id, category)
               DO UPDATE SET brand=excluded.brand, room=excluded.room,
                             capabilities=excluded.capabilities, state_json=excluded.state_json,
                             adapter=excluded.adapter, updated_at=excluded.updated_at""",
            (record["device_id"], record["brand"], record["room"], record["category"],
             json.dumps(record["capabilities"], ensure_ascii=False),
             json.dumps(record.get("state", {}), ensure_ascii=False),
             record["adapter"], time.time()),
        )

    def list_all(self) -> List[dict]:
        rows = self.db.query("SELECT * FROM devices ORDER BY category, device_id")
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["capabilities"] = json.loads(d.pop("capabilities"))
            except Exception:
                d["capabilities"] = []
            try:
                d["state"] = json.loads(d.pop("state_json")) if d.get("state_json") else {}
            except Exception:
                d["state"] = {}
            out.append(d)
        return out
