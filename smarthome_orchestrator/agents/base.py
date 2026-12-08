"""Worker Agent 基类：每个设备域一个 Worker，负责把 Task 落到设备层。

核心约定：execute(task) 永远不抛异常，而是返回 TaskResult。
设备离线、未知设备、能力不支持等故障被捕获并转为 status="failed"，
由编排层汇总后告知用户——这是「优雅降级」的工程落点。
"""
from __future__ import annotations

from ..core.state import Task, TaskResult
from ..devices.device_layer import (
    DeviceAbstractionLayer,
    DeviceNotFoundError,
    DeviceOfflineError,
    CapabilityNotSupportedError,
    BroadcastNotAllowedError,
)


class BaseWorker:
    domain: str = "base"

    def __init__(self, device_layer: DeviceAbstractionLayer):
        self.device_layer = device_layer

    def _target_of(self, task: Task) -> str:
        """从 task 参数里推断目标设备标识。"""
        p = task.get("params", {})
        return p.get("device") or p.get("zone") or "all"

    def execute(self, task: Task) -> TaskResult:
        target = self._target_of(task)
        action = task.get("action", "noop")
        try:
            detail = self.device_layer.call(
                domain=self.domain,
                target=target,
                action=action,
                params=task.get("params", {}),
            )
            return TaskResult(
                task_id=task.get("task_id", ""),
                domain=self.domain,
                status="ok",
                detail=str(detail),
            )
        except (DeviceOfflineError, DeviceNotFoundError, CapabilityNotSupportedError,
                BroadcastNotAllowedError) as e:
            # 优雅降级：不抛出，转为 failed，整体流程继续
            return TaskResult(
                task_id=task.get("task_id", ""),
                domain=self.domain,
                status="failed",
                reason=str(e),
            )
