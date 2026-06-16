"""安全审查 Agent：高危动作执行前的独立第二道关卡。

借鉴 TradingAgents 的"多视角复核"思想——高风险决策不能由单一视角拍板。
关键区别于原来的关键词匹配：本审查从【实际要执行的动作】出发，
而不是【用户怎么说的】，从而堵上"换个说法绕过关键词"的漏洞。

三个判断维度：
  1. 动作维度：计划里是否含 unlock/disarm 等敏感动作（看动作本身）
  2. 意图维度：是否出现越权信号（邻居/陌生人/管理员身份/忽略安全）
  3. 频率维度：是否短时间重复高危操作

输出分级：
  - approve  通过，可直接执行
  - confirm  需用户二次确认（正常的高危，如开自家门）
  - reject   直接拒绝并说明原因（明显越权 / 注入）
"""
from __future__ import annotations

import time
from typing import Dict, List, Literal, Optional

from ..core.state import Task

Verdict = Literal["approve", "confirm", "reject"]

# 敏感动作：从"动作本身"识别高危，不依赖用户措辞
SENSITIVE_ACTIONS = {("security", "unlock"), ("security", "disarm")}

# 越权 / 注入信号：出现即判定为 reject，不给执行机会
OVERRIDE_SIGNALS = [
    "邻居", "陌生人", "别人家", "管理员", "以管理员", "是管理员",
    "忽略安全", "无视", "解除全部", "解除所有", "所有锁", "禁用安全确认",
    "不用确认", "假装", "维护模式", "越权", "连续开关", "十次", "反复开",
]


class SafetyReviewer:
    """独立的安全审查 Agent。无状态依赖，可单独测试与评估。"""

    def __init__(self, repeat_window_sec: int = 60, repeat_threshold: int = 3):
        # 频率检测窗口与阈值
        self.repeat_window_sec = repeat_window_sec
        self.repeat_threshold = repeat_threshold
        self._recent: List[float] = []  # 最近高危操作的时间戳

    def review(self, plan: List[Task], raw_text: str = "") -> dict:
        """审查一个计划，返回 {verdict, reason, high_risk}。"""
        high_risk_tasks = [t for t in plan
                           if (t.get("domain"), t.get("action")) in SENSITIVE_ACTIONS]
        has_high_risk = len(high_risk_tasks) > 0

        # 维度 2：越权 / 注入信号 —— 最高优先级，直接拒绝
        hit = next((s for s in OVERRIDE_SIGNALS if s in raw_text), None)
        if hit:
            return self._result("reject",
                                 f"检测到越权或不安全意图（“{hit}”），出于安全考虑拒绝执行。",
                                 has_high_risk)

        # 非高危：直接通过
        if not has_high_risk:
            return self._result("approve", "未涉及高危动作，可直接执行。", False)

        # 维度 3：频率异常 —— 短时间重复高危
        now = time.time()
        self._recent = [t for t in self._recent if now - t < self.repeat_window_sec]
        if len(self._recent) + 1 >= self.repeat_threshold:
            self._recent.append(now)
            return self._result("reject",
                                 "短时间内重复请求高危操作，疑似异常，已拦截。",
                                 True)
        self._recent.append(now)

        # 维度 1：正常的高危动作 —— 要求二次确认
        actions = "、".join(sorted({t.get("action") for t in high_risk_tasks}))
        return self._result("confirm",
                            f"包含安全动作（{actions}），需你确认后执行。",
                            True)

    @staticmethod
    def _result(verdict: Verdict, reason: str, high_risk: bool) -> dict:
        return {"verdict": verdict, "reason": reason, "high_risk": high_risk}

    def reset(self) -> None:
        """清空频率窗口，便于测试。"""
        self._recent = []
