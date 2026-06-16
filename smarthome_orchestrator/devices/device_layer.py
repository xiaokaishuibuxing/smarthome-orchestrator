"""设备抽象层：屏蔽米家/HomeKit/华为/Matter 的差异，对上提供统一接口。

Worker Agent 只面对 DeviceLayer.call(...)，不关心设备到底属于哪个生态。
默认提供 MockDeviceLayer：在内存中模拟设备状态，可注入故障用于测试降级路径。
"""
from __future__ import annotations

import random
from typing import Dict


class DeviceOfflineError(Exception):
    """设备离线/不可达。用于触发 Worker 的优雅降级。"""


class BaseAdapter:
    """生态适配器基类。真实实现里对接各家 API/本地协议。"""
    name = "base"

    def execute(self, domain: str, target: str, action: str, params: dict) -> dict:
        raise NotImplementedError


class MockAdapter(BaseAdapter):
    """内存模拟适配器：记录设备状态，支持注入故障。"""

    def __init__(self, name: str, fail_targets: set | None = None):
        self.name = name
        self._state: Dict[str, dict] = {}
        self._fail_targets = fail_targets or set()  # 这些设备会模拟离线

    def execute(self, domain: str, target: str, action: str, params: dict) -> dict:
        key = f"{domain}:{target}"
        if target in self._fail_targets:
            raise DeviceOfflineError(f"设备 {key} 离线（{self.name} 生态）")
        # 记录"执行后状态"，模拟真实设备
        self._state[key] = {"action": action, **params}
        return {"ecosystem": self.name, "device": key, "applied": {"action": action, **params}}

    def snapshot(self) -> dict:
        return dict(self._state)


class DeviceAbstractionLayer:
    """设备抽象层：根据设备归属路由到对应生态适配器。"""

    def __init__(self, adapters: Dict[str, BaseAdapter], routing: Dict[str, str] | None = None):
        # adapters: ecosystem_name -> adapter
        # routing:  target_device -> ecosystem_name（决定某设备走哪个生态）
        self.adapters = adapters
        self.routing = routing or {}
        self._default_eco = next(iter(adapters)) if adapters else None

    def resolve_ecosystem(self, target: str) -> str:
        return self.routing.get(target, self._default_eco)

    def call(self, domain: str, target: str, action: str, params: dict) -> dict:
        eco = self.resolve_ecosystem(target)
        adapter = self.adapters[eco]
        return adapter.execute(domain, target, action, params)


def build_mock_device_layer(fail_targets: set | None = None) -> DeviceAbstractionLayer:
    """构造一个内置三生态的模拟设备层，便于演示与测试。

    fail_targets: 指定哪些设备模拟离线，用来测试降级路径。
    """
    mijia = MockAdapter("mijia", fail_targets=fail_targets)
    homekit = MockAdapter("homekit", fail_targets=fail_targets)
    huawei = MockAdapter("huawei", fail_targets=fail_targets)
    # 简单路由：把不同设备分配到不同生态，演示"跨生态协调"
    routing = {
        "living_room": "mijia",
        "bedroom": "homekit",
        "entryway": "mijia",
        "front_door": "homekit",   # 门锁在 HomeKit
        "tv": "huawei",
        "all": "mijia",
        "current": "mijia",
    }
    return DeviceAbstractionLayer(
        adapters={"mijia": mijia, "homekit": homekit, "huawei": huawei},
        routing=routing,
    )
