"""审计查询工具：演示"出了事怎么追溯"。

运行：
    python -m smarthome_orchestrator.storage.audit_cli            # 全部
    python -m smarthome_orchestrator.storage.audit_cli reject     # 只看被拒绝的
    python -m smarthome_orchestrator.storage.audit_cli stats      # 裁决统计

这是智能家居这类涉及人身安全的产品做合规与追责的刚需：
每个高危操作都留痕——谁、何时、什么动作、系统怎么裁决、是否执行。
"""
from __future__ import annotations

import sys
import time

from .database import Database, DEFAULT_DB_PATH
from .repository import AuditRepository


def _fmt_ts(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    db = Database(DEFAULT_DB_PATH)
    audit = AuditRepository(db)

    if arg == "stats":
        dist = audit.count_by_verdict()
        print("="*50)
        print("审计日志 · 裁决分布")
        print("="*50)
        if not dist:
            print("（暂无审计记录，先跑一些高危请求）")
        for v, c in dist.items():
            print(f"  {v:<10} {c} 条")
        print("="*50)
        return

    verdict = arg if arg in ("approve", "confirm", "reject") else None
    rows = audit.query(verdict=verdict, limit=50)

    print("="*72)
    title = f"审计日志{f'（裁决={verdict}）' if verdict else '（全部）'}"
    print(title)
    print("="*72)
    if not rows:
        print("（暂无记录）")
    for r in rows:
        flag = "✓执行" if r["executed"] else "✗未执行"
        print(f"[{_fmt_ts(r['ts'])}] user={r['user_id']} | {r['verdict']:<8} | {flag}")
        print(f"    指令：{r['user_input']}")
        if r["action"]:
            print(f"    高危动作：{r['action']}")
        if r["reason"]:
            print(f"    理由：{r['reason']}")
    print("="*72)
    print(f"共 {len(rows)} 条")


if __name__ == "__main__":
    main()
