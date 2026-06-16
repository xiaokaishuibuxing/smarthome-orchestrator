"""长期记忆：记住用户的结构化偏好，让系统从"无状态"走向"个性化"。

借鉴 TradingAgents 的"决策日志 + 反思注入"思想，但做了关键裁剪：
  - 只存【结构化偏好】（场景/设备 -> 参数），不存原始对话，精准且好审计。
  - 只在用户【显式表达】偏好时写入，绝不偷偷学习，避免偏好漂移。
  - 本地 JSON 存储、不上云，对应 PRD 的"本地优先、最小化采集"。

数据结构示意（preferences.json）：
{
  "hvac": {"temp": 22},          # 用户偏好空调 22 度
  "light": {"brightness": 40}    # 用户偏好灯光 40%
}
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

DEFAULT_PATH = os.path.expanduser("~/.smarthome/preferences.json")


class PreferenceMemory:
    """用户偏好的读 / 写 / 应用。"""

    def __init__(self, path: str = DEFAULT_PATH):
        self.path = path
        self._data: Dict[str, Dict[str, Any]] = self._load()

    def _load(self) -> Dict[str, Dict[str, Any]]:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
                return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass  # 存储失败不应阻断主流程

    # ---- 写入：只在用户显式表达偏好时调用 ----
    def remember(self, domain: str, key: str, value: Any) -> None:
        """记住某设备域的一个偏好，如 remember('hvac', 'temp', 22)。"""
        self._data.setdefault(domain, {})[key] = value
        self._save()

    # ---- 读取：规划阶段查询 ----
    def get(self, domain: str, key: str, default: Any = None) -> Any:
        return self._data.get(domain, {}).get(key, default)

    def get_domain(self, domain: str) -> Dict[str, Any]:
        return dict(self._data.get(domain, {}))

    def all(self) -> Dict[str, Dict[str, Any]]:
        return {k: dict(v) for k, v in self._data.items()}

    def clear(self) -> None:
        self._data = {}
        self._save()


class InMemoryPreferenceMemory(PreferenceMemory):
    """不落盘的内存版，供测试 / 评测用，避免污染真实偏好文件。"""

    def __init__(self):
        self.path = "<memory>"
        self._data = {}

    def _load(self):  # noqa
        return {}

    def _save(self):  # noqa
        pass


class DBPreferenceMemory:
    """数据库版偏好记忆：底层走 SQLite 仓储，绑定到某个 user_id。

    暴露与 PreferenceMemory 完全相同的接口（remember/get/get_domain/all），
    因此规划器无需任何改动即可切换到数据库——这就是仓储抽象的价值。
    """

    def __init__(self, repo, user_id: str = "default"):
        self._repo = repo          # storage.repository.PreferenceRepository
        self.user_id = user_id

    def remember(self, domain: str, key: str, value):
        self._repo.set(self.user_id, domain, key, value)

    def get(self, domain: str, key: str, default=None):
        return self._repo.get(self.user_id, domain, key, default)

    def get_domain(self, domain: str):
        return self.all().get(domain, {})

    def all(self):
        return self._repo.all_for_user(self.user_id)

    def clear(self):
        pass  # 审计场景下偏好不应随意清空，留空实现
