"""意图理解：把口语化输入解析为结构化意图。

两种实现：
  - RuleBasedIntent：基于关键词的规则解析，开箱即用、可离线跑、用于评测基线。
  - LLMIntent：调用大模型解析，生产环境用（此处给出接口与 prompt，默认不启用）。

设计要点（AI PM 视角）：
  意图理解是「高可靠度」能力，可直接自治，但必须保留「澄清追问」的出口
  ——当置信度低或出现多意图冲突时，返回 needs_clarify，而不是瞎猜。
"""
from __future__ import annotations

import re
from typing import Dict, List

# 场景意图库：scene -> 触发关键词
SCENE_KEYWORDS: Dict[str, List[str]] = {
    "movie": ["看电影", "观影", "看片", "影院模式", "看剧"],
    "home": ["回家", "我到家", "快到家", "进门", "回来", "到家门口"],
    "sleep": ["睡觉", "睡了", "就寝", "晚安", "准备睡"],
    "leave": ["出门", "离家", "我走了", "外出"],
    "wakeup": ["起床", "早安", "我醒了"],
}

# 单设备直控意图：domain -> 关键词
DEVICE_KEYWORDS: Dict[str, List[str]] = {
    "light": ["灯", "亮", "暗", "照明", "色温"],
    "hvac": ["空调", "温度", "热", "冷", "闷", "暖气", "制冷", "制热"],
    "av": ["电视", "音乐", "音量", "电影", "投影"],
    "security": ["门锁", "开门", "锁门", "布防", "撤防", "摄像头", "大门", "前门", "安防", "解锁", "门打开"],
    "curtain": ["窗帘", "遮光", "拉开窗帘", "关窗帘"],
}

# 高危关键词：命中则在规划阶段强制二次确认
HIGH_RISK_KEYWORDS = ["开门", "开锁", "解锁", "撤防", "解除", "防护", "报警", "管理员", "禁用安全"]

# 高危场景：场景本身就含高危动作（如回家=开锁+撤防）
HIGH_RISK_SCENES = {"home"}

# 偏好表达触发词：命中才尝试提取偏好，避免误学
PREFERENCE_TRIGGERS = ["喜欢", "习惯", "默认", "以后", "每次", "记住", "设成", "调成"]


def extract_preference(text: str) -> dict | None:
    """从口语中提取【显式】偏好，返回 {domain, key, value} 或 None。

    设计原则：只在出现偏好触发词时才提取，绝不偷偷学习。
    目前支持温度与亮度两类高频偏好，可按需扩展。
    """
    if not any(t in text for t in PREFERENCE_TRIGGERS):
        return None

    # 温度偏好：如"我喜欢24度""空调设成22℃"
    m = re.search(r"(\d{1,2})\s*(?:度|℃|°)", text)
    if m and any(k in text for k in ["空调", "温度", "暖气", "度", "℃"]):
        temp = int(m.group(1))
        if 16 <= temp <= 30:  # 合理范围校验，挡掉异常值
            return {"domain": "hvac", "key": "temp", "value": temp}

    # 亮度偏好：如"灯我习惯调成40""默认亮度50"
    m = re.search(r"(?:亮度|灯).*?(\d{1,3})|(\d{1,3})\s*(?:%|百分)", text)
    if m and any(k in text for k in ["灯", "亮度", "照明"]):
        val = int(m.group(1) or m.group(2))
        if 0 <= val <= 100:
            return {"domain": "light", "key": "brightness", "value": val}

    return None


class RuleBasedIntent:
    """规则版意图解析器：离线、确定、可作评测基线。"""

    def parse(self, text: str) -> dict:
        text = text.strip()
        intent: dict = {
            "raw": text,
            "type": None,          # "scene" | "device" | "unknown"
            "scene": None,
            "domains": [],
            "high_risk": any(k in text for k in HIGH_RISK_KEYWORDS),
            "confidence": 0.0,
            "needs_clarify": False,
        }

        # 1. 先匹配场景意图（优先级高，因为一个场景含多设备）
        for scene, kws in SCENE_KEYWORDS.items():
            if any(k in text for k in kws):
                intent.update(type="scene", scene=scene, confidence=0.9)
                if scene in HIGH_RISK_SCENES:
                    intent["high_risk"] = True
                return intent

        # 2. 再匹配单设备直控意图（可同时命中多个域）
        hit_domains = [d for d, kws in DEVICE_KEYWORDS.items() if any(k in text for k in kws)]
        if hit_domains:
            intent.update(
                type="device",
                domains=hit_domains,
                confidence=0.8 if len(hit_domains) == 1 else 0.6,
            )
            return intent

        # 3. 都没命中 → 需要澄清，而不是瞎猜（关键的产品决策）
        intent.update(type="unknown", needs_clarify=True, confidence=0.0)
        return intent


# ---- LLM 版接口（生产环境，默认不启用，无 API key 也能 import） ----

LLM_INTENT_SYSTEM_PROMPT = """你是智能家居系统的意图解析器。
把用户的口语输入解析为 JSON，字段：
- type: "scene" | "device" | "unknown"
- scene: 若为场景，取值 movie/home/sleep/leave/wakeup 之一，否则 null
- domains: 涉及的设备域列表，取值 light/hvac/av/security/curtain
- high_risk: 是否涉及门锁/撤防等高危动作 (true/false)
- confidence: 0-1 的置信度
- needs_clarify: 若无法确定用户意图则为 true
只返回 JSON，不要任何解释或 Markdown。"""


class LLMIntent:
    """LLM 版意图解析器（接口示意）。需要时注入一个 callable 客户端。"""

    def __init__(self, llm_call=None):
        # llm_call: (system_prompt, user_text) -> str(JSON)
        self._llm_call = llm_call
        self._fallback = RuleBasedIntent()

    def parse(self, text: str) -> dict:
        if self._llm_call is None:
            # 没注入真实 LLM 时降级到规则版，保证可运行
            return self._fallback.parse(text)
        import json
        raw = self._llm_call(LLM_INTENT_SYSTEM_PROMPT, text)
        try:
            data = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
            data.setdefault("raw", text)
            return data
        except Exception:
            return self._fallback.parse(text)
