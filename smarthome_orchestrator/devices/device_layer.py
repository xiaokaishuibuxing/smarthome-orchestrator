"""设备抽象层：屏蔽米家/HomeKit/华为/Matter 的差异，对上提供统一接口。

Worker Agent 只面对 DeviceLayer.call(...)，不关心设备到底属于哪个生态。
默认提供 MockDeviceLayer：在内存中模拟设备状态，可注入故障用于测试降级路径。

v1.5.0 新增设备注册表（DeviceRegistry）：动作下发前校验设备是否存在、
归属域是否匹配、能力是否支持；未知设备或能力不支持返回结构化错误，
由 Worker 转为 failed 回执，不抛异常中断整体流程。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set


class DeviceOfflineError(Exception):
    """设备离线/不可达。用于触发 Worker 的优雅降级。"""


class DeviceNotFoundError(Exception):
    """注册表中不存在该设备标识。"""


class CapabilityNotSupportedError(Exception):
    """设备存在但不支持该动作（能力不匹配）。"""


class BroadcastNotAllowedError(Exception):
    """按设备动作不允许使用广播/缺省目标（v1.5.0 安全修复）。

    开锁这类必须落到具体登记设备的动作，若目标为 all/current 或参数缺失，
    一律拒绝，防止绕过注册表的存在性与能力校验。
    """


@dataclass
class DeviceRecord:
    """注册表中的一条设备目录记录。

    device_id: 设备标识（与 Worker 参数里的 device / zone 对应）
    brand: 生态品牌名（mock 演示用，不代表真实硬件接入）
    room: 所属区域
    category: 设备域（light / hvac / av / security / curtain）
    capabilities: 支持的动作集合
    state: 最近一次执行后的状态快照（Mock 数据）
    adapter: 归属适配器/生态名
    """
    device_id: str
    brand: str
    room: str
    category: str
    capabilities: List[str]
    state: dict = field(default_factory=dict)
    adapter: str = "mock"

    def supports(self, action: str) -> bool:
        return action in set(self.capabilities)


def _record_key(device_id: str, category: str) -> str:
    return f"{device_id}::{category}"


class DeviceRegistry:
    """内存设备目录：注册、查询、能力校验。

    同一标识（如 living_room）可在不同域各有一条记录，因此目录键为
    设备标识 + 设备域的复合键。演示阶段目录由 Mock 样例初始化；后续版本
    可从数据库 devices 表加载，查询接口保持不变。
    """

    def __init__(self, records: Optional[List[DeviceRecord]] = None):
        self._by_key: Dict[str, DeviceRecord] = {}
        for rec in records or []:
            self.register(rec)

    def register(self, record: DeviceRecord) -> None:
        self._by_key[_record_key(record.device_id, record.category)] = record

    def get(self, device_id: str, category: Optional[str] = None) -> Optional[DeviceRecord]:
        if category is not None:
            return self._by_key.get(_record_key(device_id, category))
        for rec in self._by_key.values():
            if rec.device_id == device_id:
                return rec
        return None

    def all(self) -> List[DeviceRecord]:
        return list(self._by_key.values())

    def resolve(self, device_id: str, category: str, action: str) -> DeviceRecord:
        """校验设备存在、域匹配、能力支持；不满足抛结构化错误。"""
        record = self.get(device_id, category)
        if record is None:
            raise DeviceNotFoundError(f"设备 {device_id}（{category} 域）未在注册表中登记")
        if not record.supports(action):
            raise CapabilityNotSupportedError(
                f"设备 {device_id} 不支持动作 {action}")
        return record

    def update_state(self, device_id: str, state: dict) -> None:
        for rec in self._by_key.values():
            if rec.device_id == device_id:
                rec.state = {**rec.state, **state}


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


# 内置 Mock 设备目录样例：与 planner 场景模板、routing 表保持一致。
# capabilities 为演示能力集合；未列入目录的标识（如 all / current）在
# 直控映射中按"区域广播"处理，不强制单设备注册表校验。
MOCK_DEVICE_SPECS: List[DeviceRecord] = [
    DeviceRecord("living_room", "mijia", "living_room", "light",
                 ["turn_on", "turn_off", "toggle", "set_brightness"], adapter="mijia"),
    DeviceRecord("bedroom", "homekit", "bedroom", "light",
                 ["turn_on", "turn_off", "toggle", "set_brightness"], adapter="homekit"),
    DeviceRecord("entryway", "mijia", "entryway", "light",
                 ["turn_on", "turn_off", "toggle"], adapter="mijia"),
    DeviceRecord("living_room", "mijia", "living_room", "hvac",
                 ["set_temperature", "power_off", "adjust", "set_sleep_curve"], adapter="mijia"),
    DeviceRecord("bedroom", "homekit", "bedroom", "hvac",
                 ["set_temperature", "adjust", "set_sleep_curve"], adapter="homekit"),
    DeviceRecord("tv", "huawei", "living_room", "av",
                 ["power_on", "switch_source", "toggle"], adapter="huawei"),
    DeviceRecord("bedroom", "homekit", "bedroom", "curtain",
                 ["open", "close", "toggle"], adapter="homekit"),
    DeviceRecord("living_room", "mijia", "living_room", "curtain",
                 ["close", "toggle"], adapter="mijia"),
    DeviceRecord("front_door", "homekit", "entryway", "security",
                 ["unlock", "disarm", "arm", "status"], adapter="homekit"),
]

# 区域广播类标识：不对应单台设备，跳过注册表单设备校验。
BROADCAST_TARGETS: Set[str] = {"all", "current"}

# 必须落到具体登记设备的动作：广播或缺省目标一律拒绝（v1.5.0 安全修复）。
DEVICE_BOUND_ACTIONS = {("security", "unlock")}

# 系统级动作：语义上作用于整个安防系统（如整体撤防/布防/查状态），
# 允许广播目标，不强制单设备登记。
SYSTEM_LEVEL_ACTIONS = {("security", "disarm"), ("security", "arm"),
                        ("security", "status")}


class DeviceAbstractionLayer:
    """设备抽象层：根据设备归属路由到对应生态适配器，并经注册表校验。"""

    def __init__(self, adapters: Dict[str, BaseAdapter], routing: Dict[str, str] | None = None,
                 registry: Optional[DeviceRegistry] = None):
        # adapters: ecosystem_name -> adapter
        # routing:  target_device -> ecosystem_name（决定某设备走哪个生态）
        self.adapters = adapters
        self.routing = routing or {}
        self.registry = registry or DeviceRegistry(list(MOCK_DEVICE_SPECS))
        self._default_eco = next(iter(adapters)) if adapters else None

    def resolve_ecosystem(self, target: str) -> str:
        return self.routing.get(target, self._default_eco)

    def call(self, domain: str, target: str, action: str, params: dict) -> dict:
        # 按设备动作（如开锁）不允许广播/缺省目标，防止绕过注册表校验；
        # 其余广播标识跳过单设备目录校验；单设备先过注册表存在性与能力校验。
        if target in BROADCAST_TARGETS:
            if (domain, action) in DEVICE_BOUND_ACTIONS:
                raise BroadcastNotAllowedError(
                    f"动作 {action} 必须指定已登记的具体设备，"
                    f"不允许广播目标 {target}")
        else:
            self.registry.resolve(target, domain, action)
        eco = self.resolve_ecosystem(target)
        adapter = self.adapters[eco]
        result = adapter.execute(domain, target, action, params)
        self.registry.update_state(target, {"action": action, **params})
        return result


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
        registry=DeviceRegistry(list(MOCK_DEVICE_SPECS)),
    )
