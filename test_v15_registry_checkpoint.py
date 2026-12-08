"""v1.5.0 验证：设备注册表与能力校验、thread_id + 检查点恢复、错误短路、
数据库增量迁移（devices 表、request_history 两个可空列）。

运行（仓库根目录）：
    python test_v15_registry_checkpoint.py
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile

from smarthome_orchestrator.core.graph import Orchestrator
from smarthome_orchestrator.core.state import Task
from smarthome_orchestrator.devices.device_layer import (
    DeviceRegistry, DeviceRecord, DeviceNotFoundError, CapabilityNotSupportedError,
    build_mock_device_layer,
)
from smarthome_orchestrator.observability.tracing import Trace
from smarthome_orchestrator.storage.database import Database, SCHEMA_VERSION
from smarthome_orchestrator.storage.repository import HistoryRepository, DeviceRepository

FAILURES = []


def check(name: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        FAILURES.append(name)


print("=" * 64)
print("1. 设备注册表：存在性 + 域匹配 + 能力校验")
print("=" * 64)
records = [
    DeviceRecord("living_room", "mijia", "living_room", "light",
                 ["turn_on", "turn_off", "toggle", "set_brightness"], adapter="mijia"),
    DeviceRecord("tv", "huawei", "living_room", "av",
                 ["power_on", "switch_source", "toggle"], adapter="huawei"),
]
registry = DeviceRegistry(records)

rec = registry.resolve("living_room", "light", "set_brightness")
check("已登记设备能力支持通过", rec.device_id == "living_room")

try:
    registry.resolve("projector", "light", "toggle")
    check("未知设备抛 DeviceNotFoundError", False)
except DeviceNotFoundError:
    check("未知设备抛 DeviceNotFoundError", True)

try:
    registry.resolve("tv", "av", "reboot")
    check("能力不支持抛 CapabilityNotSupportedError", False)
except CapabilityNotSupportedError:
    check("能力不支持抛 CapabilityNotSupportedError", True)

# Worker 层：未知目标转为 failed 回执，不抛异常
layer = build_mock_device_layer()
orc = Orchestrator(device_layer=layer)
state = orc.run("打开客厅投影灯")
results = state.get("results", [])
check("单设备动作均返回结构化回执", len(results) >= 1)
# 直控映射的 target 为广播标识；未知设备场景直接走注册表异常路径验证
try:
    layer.call("light", "projector", "toggle", {"zone": "projector"})
    check("未知设备在设备层抛结构化错误", False)
except DeviceNotFoundError:
    check("未知设备在设备层抛结构化错误", True)

print("\n" + "=" * 64)
print("2. thread_id 与节点检查点")
print("=" * 64)
orc2 = Orchestrator(thread_id="thread-demo-001")
state = orc2.run("我要看电影")
cp = state.get("checkpoint", {})
check("thread_id 已写入状态", state.get("thread_id") == "thread-demo-001",
      state.get("thread_id", ""))
completed = cp.get("completed_nodes", [])
check("检查点记录已完成节点", {"understand", "plan", "review", "dispatch", "summarize"} <= set(completed),
      " → ".join(completed))
check("检查点保存计划快照", len(cp.get("plan", [])) == len(state.get("plan", [])))
check("检查点保存结果快照", len(cp.get("results", [])) == len(state.get("results", [])))

# 带上次检查点恢复：已完成节点记录保留
state2 = orc2.run("把客厅灯调暗一点", checkpoint=cp)
check("恢复后检查点节点记录保留", "understand" in state2.get("checkpoint", {}).get("completed_nodes", []))

print("\n" + "=" * 64)
print("3. 错误短路：上游 error 存在时不再分发后续动作")
print("=" * 64)
state3 = Orchestrator().run("我要看电影")
state3["error"] = {"stage": "plan", "reason": "注入的测试错误"}
# 直接调用 dispatch 节点验证短路
orc3 = Orchestrator()
out = orc3.nodes.dispatch(state3)
check("error 短路时 results 为空", out.get("results") == [])
check("短路 trace 标记跳过", "dispatch=skipped:upstream_error" in out.get("trace", []))
summary = orc3.nodes.summarize(state3)
check("error 状态汇总生成中断回复", summary.get("response", "").startswith("⚠️"),
      summary.get("response", ""))

print("\n" + "=" * 64)
print("4. 持久化：历史仓储记录 thread_id / 检查点；设备目录仓储落盘")
print("=" * 64)
db = Database(":memory:")
hist = HistoryRepository(db)
dev_repo = DeviceRepository(db)
orc3 = Orchestrator(history_repo=hist, device_layer=build_mock_device_layer())
tr = Trace("我要看电影")
orc3.run("我要看电影", trace=tr)
rows = hist.recent()
check("历史记录写入成功", len(rows) == 1)
if rows:
    row = rows[0]
    check("历史记录携带 thread_id", bool(row.get("thread_id")))
    check("历史记录携带检查点", isinstance(row.get("checkpoint"), dict))

dev_repo.upsert({
    "device_id": "tv", "brand": "huawei", "room": "living_room", "category": "av",
    "capabilities": ["power_on", "switch_source", "toggle"], "state": {}, "adapter": "huawei",
})
dev_rows = dev_repo.list_all()
check("设备目录仓储可回读", any(r["device_id"] == "tv" for r in dev_rows))
if dev_rows:
    check("能力集合反序列化为列表", isinstance(dev_rows[0]["capabilities"], list))

print("\n" + "=" * 64)
print("5. 旧库兼容迁移：补 thread_id / checkpoint_json 列；schema 版本 =", SCHEMA_VERSION)
print("=" * 64)
legacy_path = os.path.join(tempfile.gettempdir(), "test_smarthome_legacy.db")
if os.path.exists(legacy_path):
    os.remove(legacy_path)
# 先按 v1.4 旧结构建库（缺两个新列）
conn = sqlite3.connect(legacy_path)
conn.execute("""CREATE TABLE request_history (
    trace_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, ts REAL NOT NULL,
    user_input TEXT NOT NULL, scene TEXT, verdict TEXT, final_status TEXT NOT NULL,
    total_ms REAL NOT NULL, spans_json TEXT NOT NULL)""")
conn.commit()
conn.close()

db2 = Database(legacy_path)
cols = {r["name"] for r in db2.query("PRAGMA table_info(request_history)")}
check("旧库补齐 thread_id 列", "thread_id" in cols)
check("旧库补齐 checkpoint_json 列", "checkpoint_json" in cols)
meta = db2.query("SELECT schema_version FROM schema_meta")
check("schema_meta 记录当前结构版本", any(r["schema_version"] == SCHEMA_VERSION for r in meta))
# 旧库业务表数据不受影响：写一条历史再重启读取
hist2 = HistoryRepository(db2)
tr2 = Trace("迁移验证")
hist2.save(tr2.to_dict(), user_id="kevin", thread_id="legacy-thread", checkpoint={"completed_nodes": []})
db2.close()
db3 = Database(legacy_path)
rows3 = HistoryRepository(db3).recent()
check("迁移后历史记录可读", len(rows3) == 1 and rows3[0].get("thread_id") == "legacy-thread")
db3.close()
os.remove(legacy_path)

print("\n" + "=" * 64)
if FAILURES:
    print(f"测试未通过：{len(FAILURES)} 项 — {', '.join(FAILURES)}")
    raise SystemExit(1)
print("v1.5.0 测试全部通过 ✓")
