"""数据持久化层：SQLite 数据库与表结构。

为什么用 SQLite：
  - 零配置、零依赖（Python 内置），项目仍可"双击即跑"，保证可复现。
  - 是真正的关系型数据库：支持 SQL、事务、索引，企业级概念一应俱全。
  - 通过仓储模式（repository.py）抽象，未来换 PostgreSQL 只需改适配层。

核心表：
  preferences      用户偏好（替代原 JSON 文件）
  audit_log        审计日志（高危操作留痕，append-only 只增不改，合规关键）
  request_history  请求历史（替代内存 trace，可长期回溯）
  devices          设备目录注册表（v1.5.0 新增；演示样例可从内存目录同步）

另含 schema_meta 表：记录数据库结构版本，启动时与 SCHEMA_VERSION 比对；
迁移只做增量建表 / 加列，不删除旧列或旧数据。
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from typing import Optional

DEFAULT_DB_PATH = os.path.expanduser("~/.smarthome/smarthome.db")

# 数据库结构版本：表结构发生变更时递增；只新增可空列、不破坏旧行时视为兼容变更。
# 该版本独立于产品 __version__，不与之混用。
# v1.5.0：新增 devices 表；request_history 增加可空列 thread_id、checkpoint_json。
SCHEMA_VERSION = "2"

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
    spans_json  TEXT NOT NULL,   -- 完整 span 链路（JSON）
    thread_id   TEXT,            -- v1.5.0：请求线程标识（可空，旧行为空）
    checkpoint_json TEXT         -- v1.5.0：检查点快照 JSON（可空，旧行为空）
);

CREATE INDEX IF NOT EXISTS idx_hist_user_ts ON request_history (user_id, ts);

CREATE TABLE IF NOT EXISTS devices (
    device_id   TEXT NOT NULL,
    brand       TEXT NOT NULL,
    room        TEXT NOT NULL,
    category    TEXT NOT NULL,
    capabilities TEXT NOT NULL, -- JSON 数组：支持的动作集合
    state_json  TEXT,            -- 最近状态快照 JSON（Mock 演示数据）
    adapter     TEXT NOT NULL,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (device_id, category)
);

CREATE INDEX IF NOT EXISTS idx_devices_category ON devices (category);

CREATE TABLE IF NOT EXISTS schema_meta (
    schema_version TEXT PRIMARY KEY,
    applied_at     REAL NOT NULL,
    notes          TEXT
);
"""

# v1.5.0 兼容迁移：旧库已存在 request_history 时补两个可空列；新库由 SCHEMA 直接建出。
_HISTORY_COLUMNS = {
    "thread_id": "ALTER TABLE request_history ADD COLUMN thread_id TEXT",
    "checkpoint_json": "ALTER TABLE request_history ADD COLUMN checkpoint_json TEXT",
}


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
        self._migrate_history_columns()
        self._record_schema_version()
        self.conn.commit()

    def _existing_columns(self, table: str) -> set:
        rows = self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        return {r["name"] for r in rows}

    def _migrate_history_columns(self) -> None:
        """旧库增量补列；列已存在时跳过，不删除旧列或旧数据。"""
        columns = self._existing_columns("request_history")
        for col, ddl in _HISTORY_COLUMNS.items():
            if col not in columns:
                self.conn.execute(ddl)

    def _record_schema_version(self) -> None:
        """记录当前 schema 版本；已存在相同版本时不重复写入。"""
        existing = self.conn.execute(
            "SELECT schema_version FROM schema_meta WHERE schema_version = ?",
            (SCHEMA_VERSION,),
        ).fetchone()
        if existing is None:
            self.conn.execute(
                "INSERT INTO schema_meta (schema_version, applied_at, notes) VALUES (?, ?, ?)",
                (SCHEMA_VERSION, time.time(),
                 "v1.5.0: add devices table; request_history thread_id, checkpoint_json"),
            )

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
