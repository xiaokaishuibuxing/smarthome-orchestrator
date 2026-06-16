"""四个（+窗帘共五个）具体 Worker Agent。

每个 Worker 继承 BaseWorker，只需声明自己的 domain。
真实项目里，各 Worker 可以挂载本域专属工具、用更小的模型做局部决策；
此处保持精简，把"专责单一域"的结构表达清楚即可。
"""
from __future__ import annotations

from .base import BaseWorker


class LightAgent(BaseWorker):
    domain = "light"


class HvacAgent(BaseWorker):
    domain = "hvac"


class AvAgent(BaseWorker):
    domain = "av"


class SecurityAgent(BaseWorker):
    """安防 Worker：高危域。注意——是否需要二次确认由编排层把关，
    Worker 自身只在「已确认」的前提下被调用。"""
    domain = "security"


class CurtainAgent(BaseWorker):
    domain = "curtain"
