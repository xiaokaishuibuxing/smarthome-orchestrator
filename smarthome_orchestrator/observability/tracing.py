"""可观测性：全链路执行轨迹（trace）收集。

为每次请求生成一条 trace，记录每个节点（意图→规划→审查→执行）的
输入摘要、输出摘要、耗时、状态。这是真实 AI 产品里 LangSmith /
OpenTelemetry 做的事，这里用零依赖的方式实现，可本地落盘、可回溯。

数据结构：
  Trace
    ├─ trace_id, user_input, started_at, total_ms, final_status
    ├─ retrieval: {retrieved, context} 规划阶段检索上下文（可选）
    └─ spans: [ Span(node, status, duration_ms, detail), ... ]
"""
from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional

DEFAULT_TRACE_PATH = os.path.expanduser("~/.smarthome/traces.jsonl")


class Span:
    """单个节点的执行片段。"""

    def __init__(self, node: str):
        self.node = node
        self.status: str = "ok"
        self.detail: str = ""
        self._t0 = time.perf_counter()
        self.duration_ms: float = 0.0

    def end(self, status: str = "ok", detail: str = "") -> "Span":
        self.duration_ms = round((time.perf_counter() - self._t0) * 1000, 2)
        self.status = status
        self.detail = detail
        return self

    def to_dict(self) -> dict:
        return {"node": self.node, "status": self.status,
                "duration_ms": self.duration_ms, "detail": self.detail}


class Trace:
    """一次完整请求的执行轨迹。"""

    def __init__(self, user_input: str):
        self.trace_id = uuid.uuid4().hex[:12]
        self.user_input = user_input
        self.started_at = time.time()
        self.spans: List[Span] = []
        self.final_status: str = "ok"
        self.final_response: str = ""
        self.verdict: Optional[str] = None      # 安全审查结论
        self.scene: Optional[str] = None
        self.retrieval: Optional[dict] = None  # 检索上下文元信息（可选）
        self._t0 = time.perf_counter()
        self.total_ms: float = 0.0

    def span(self, node: str) -> Span:
        s = Span(node)
        self.spans.append(s)
        return s

    def finish(self, response: str = "", status: str = "ok") -> "Trace":
        self.total_ms = round((time.perf_counter() - self._t0) * 1000, 2)
        self.final_response = response
        self.final_status = status
        return self

    def to_dict(self) -> dict:
        return {
            "trace_id": self.trace_id,
            "user_input": self.user_input,
            "started_at": self.started_at,
            "total_ms": self.total_ms,
            "final_status": self.final_status,
            "final_response": self.final_response,
            "verdict": self.verdict,
            "scene": self.scene,
            "retrieval": self.retrieval,
            "spans": [s.to_dict() for s in self.spans],
        }


class TraceCollector:
    """收集并（可选）持久化 trace。内存保留最近 N 条，供面板读取。"""

    def __init__(self, persist: bool = True, path: str = DEFAULT_TRACE_PATH, keep: int = 200):
        self.persist = persist
        self.path = path
        self.keep = keep
        self._recent: List[dict] = []

    def record(self, trace: Trace) -> None:
        d = trace.to_dict()
        self._recent.append(d)
        if len(self._recent) > self.keep:
            self._recent = self._recent[-self.keep:]
        if self.persist:
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(d, ensure_ascii=False) + "\n")
            except Exception:
                pass

    def recent(self, n: int = 50) -> List[dict]:
        return list(reversed(self._recent[-n:]))

    def stats(self) -> dict:
        """聚合统计：成功率、各节点平均耗时、安全审查分布、平均检索命中。"""
        traces = self._recent
        if not traces:
            return {"count": 0}
        total = len(traces)
        ok = sum(1 for t in traces if t["final_status"] == "ok")
        # 各节点平均耗时
        node_times: Dict[str, List[float]] = {}
        for t in traces:
            for s in t["spans"]:
                node_times.setdefault(s["node"], []).append(s["duration_ms"])
        avg_node = {k: round(sum(v) / len(v), 2) for k, v in node_times.items()}
        # 安全审查分布
        verdicts: Dict[str, int] = {}
        for t in traces:
            v = t.get("verdict")
            if v:
                verdicts[v] = verdicts.get(v, 0) + 1
        # 平均检索命中条数
        retrieved = [int((t.get("retrieval") or {}).get("retrieved", 0)) for t in traces]
        avg_retrieved = round(sum(retrieved) / total, 2)
        return {
            "count": total,
            "success_rate": round(ok / total * 100, 1),
            "avg_total_ms": round(sum(t["total_ms"] for t in traces) / total, 2),
            "avg_retrieved": avg_retrieved,
            "avg_node_ms": avg_node,
            "verdict_dist": verdicts,
        }


# 全局默认收集器（演示用，内存版不落盘以免污染）
_default_collector: Optional[TraceCollector] = None


def get_collector() -> TraceCollector:
    global _default_collector
    if _default_collector is None:
        _default_collector = TraceCollector(persist=False)
    return _default_collector


def set_collector(c: TraceCollector) -> None:
    global _default_collector
    _default_collector = c
