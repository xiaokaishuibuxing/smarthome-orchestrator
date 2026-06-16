"""Worker 注册表：把 domain 映射到具体 Worker 实例。

新增一个设备域 = 在这里注册一个 Worker，无需改动编排逻辑。
这正是多 Agent 架构「可扩展」优势的体现。
"""
from __future__ import annotations

from typing import Dict

from .base import BaseWorker
from .workers import AvAgent, CurtainAgent, HvacAgent, LightAgent, SecurityAgent
from ..devices.device_layer import DeviceAbstractionLayer


def build_registry(device_layer: DeviceAbstractionLayer) -> Dict[str, BaseWorker]:
    workers = [
        LightAgent(device_layer),
        HvacAgent(device_layer),
        AvAgent(device_layer),
        SecurityAgent(device_layer),
        CurtainAgent(device_layer),
    ]
    return {w.domain: w for w in workers}
