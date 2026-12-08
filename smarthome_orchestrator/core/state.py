"""全局状态定义：在多个 Agent 之间流转的共享状态。

使用 TypedDict 而非 dataclass，是为了与 LangGraph 的状态图原生兼容
（LangGraph 节点返回 dict 片段，框架自动合并进全局状态）。
"""
from __future__ import annotations

from typing import Any, List, Literal, Optional, TypedDict

# 设备域：每个域对应一个 Worker Agent
Domain = Literal["light", "hvac", "av", "security", "curtain"]


class Task(TypedDict, total=False):
    """规划器产出的单个原子动作。"""
    domain: Domain          # 归属哪个 Worker
    action: str             # 动作名，如 "set_brightness"
    params: dict            # 动作参数
    depends_on: List[str]   # 依赖的 task id（用于排序）
    task_id: str            # 唯一 id


class TaskResult(TypedDict, total=False):
    """单个 Worker 执行后的回执。"""
    task_id: str
    domain: Domain
    status: Literal["ok", "failed", "skipped"]
    detail: str
    reason: str             # 失败原因（status=failed 时）


class HomeState(TypedDict, total=False):
    """全局状态：贯穿整个编排图。"""
    user_input: str                 # 原始口语输入
    intent: dict                    # 解析后的结构化意图
    plan: List[Task]                # 任务规划（动作 DAG）
    results: List[TaskResult]      # 各 Worker 执行结果
    needs_confirm: bool             # 是否触发安全确认
    confirmed: bool                 # 用户是否已确认（高危动作）
    review: dict                    # 安全审查结果 {verdict, reason, high_risk}
    rejected: bool                  # 是否被安全审查拒绝
    response: str                   # 给用户的最终自然语言回复
    trace: List[str]                # 执行轨迹（可观测 / 调试用）
    retrieval: dict                 # 规划阶段检索上下文元信息（参考用，不参与安全裁决）
    thread_id: str                  # 请求线程标识：同一会话/同一恢复链路的标识
    checkpoint: dict                # 节点边界检查点：已完成节点、计划与结果快照
    error: dict                     # 上游错误短路：{stage, reason}；存在时不再分发后续动作


def new_state(user_input: str, confirmed: bool = False,
              thread_id: Optional[str] = None) -> HomeState:
    """构造一个初始状态。

    thread_id 缺省时由调用方（Orchestrator）生成；checkpoint 记录已完成
    节点与计划/结果快照，供中断后从上次成功节点恢复。
    """
    return HomeState(
        user_input=user_input,
        intent={},
        plan=[],
        results=[],
        needs_confirm=False,
        confirmed=confirmed,
        response="",
        trace=[],
        retrieval={"retrieved": 0, "context": ""},
        thread_id=thread_id or "",
        checkpoint={"completed_nodes": [], "plan": [], "results": []},
        error={},
    )
