"""数据持久化层：SQLite 数据库与表结构。

为什么用 SQLite：
  - 零配置、零依赖（Python 内置），项目仍可"双击即跑"，保证可复现。
  - 是真正的关系型数据库：支持 SQL、事务、索引，企业级概念一应俱全。
  - 通过仓储模式（repository.py）抽象，未来换 PostgreSQL 只需改适配层。

三张核心表：
  preferences      用户偏好（替代原 JSON 文件）
  audit_log        审计日志（高危操作留痕，append-only 只增不改，合规关键）
  request_history  请求历史（替代内存 trace，可长期回溯）
"""
from __future__ import annotations

import os
import sqlite3
import threading
from typing import Optional

DEFAULT_DB_PATH = os.path.expanduser("~/.smarthome/smarthome.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (
    user_id    TEXT NOT NULL,
    domain     TEXT NOT NULL,
    pref_key   TEXT NOT NULL,
    pref_value TEXT NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, domain, pref_key)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT NOT NULL,
    ts          REAL NOT NULL,
    user_input  TEXT NOT NULL,
    action      TEXT,            -- 涉及的高危动作，如 unlock/disarm
    verdict     TEXT NOT NULL,   -- 安全审查裁决：approve/confirm/reject
    executed    INTEGER NOT NULL,-- 是否实际执行（0/1）
    reason      TEXT             -- 裁决理由 / 拒绝原因
);

CREATE INDEX IF NOT EXISTS idx_audit_user_ts ON audit_log (user_id, ts);
CREATE INDEX IF NOT EXISTS idx_audit_verdict ON audit_log (verdict);

CREATE TABLE IF NOT EXISTS request_history (
    trace_id    TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    ts          REAL NOT NULL,
    user_input  TEXT NOT NULL,
    scene       TEXT,
    verdict     TEXT,
    final_status TEXT NOT NULL,
    total_ms    REAL NOT NULL,
    spans_json  TEXT NOT NULL    -- 完整 span 链路（JSON）
);

CREATE INDEX IF NOT EXISTS idx_hist_user_ts ON request_history (user_id, ts);
"""


class Database:
    """轻量 SQLite 封装：线程安全连接 + 初始化建表。"""

    def __init__(self, path: str = DEFAULT_DB_PATH):
        self.path = path
        self._local = threading.local()
        if path != ":memory:":
            os.makedirs(os.path.dirname(path), exist_ok=True)
        # :memory: 需共享同一连接，否则每次连接是独立的库
        self._shared_conn: Optional[sqlite3.Connection] = None
        if path == ":memory:":
            self._shared_conn = self._new_conn()
        self._init()

    def _new_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")  # 提升并发读写
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    @property
    def conn(self) -> sqlite3.Connection:
        if self._shared_conn is not None:
            return self._shared_conn
        if not hasattr(self._local, "conn"):
            self._local.conn = self._new_conn()
        return self._local.conn

    def _init(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def execute(self, sql: str, params: tuple = ()):
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    def query(self, sql: str, params: tuple = ()):
        return self.conn.execute(sql, params).fetchall()

    def close(self):
        if self._shared_conn is not None:
            self._shared_conn.close()
        elif hasattr(self._local, "conn"):
            self._local.conn.close()
