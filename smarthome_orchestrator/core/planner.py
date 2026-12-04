"""任务规划：把结构化意图拆解为有依赖关系的设备动作序列（DAG）。

RuleBasedPlanner 用「场景模板 + 单设备映射」实现，离线可跑、结果确定，
适合作为评测基线与演示。LLMPlanner 给出生产接口。

设计要点：
  - 影音场景里"先开机再切信源"是有顺序依赖的，用 depends_on 表达。
  - 高危动作（开锁）单独标记，由编排图决定是否需要二次确认。
  - 可选接入 Retriever：检索上下文作为规划参考，不改变动作本身与高危判断。
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from .state import Task

# 场景模板：scene -> 动作列表。task_id 用于表达依赖。
SCENE_TEMPLATES = {
    "movie": [
        {"task_id": "m1", "domain": "light", "action": "set_brightness",
         "params": {"zone": "living_room", "brightness": 20}},
        {"task_id": "m2", "domain": "curtain", "action": "close",
         "params": {"zone": "living_room"}},
        {"task_id": "m3", "domain": "av", "action": "power_on",
         "params": {"device": "tv"}},
        {"task_id": "m4", "domain": "av", "action": "switch_source",
         "params": {"device": "tv", "source": "HDMI1"}, "depends_on": ["m3"]},
        {"task_id": "m5", "domain": "hvac", "action": "set_temperature",
         "params": {"zone": "living_room", "temp": 24, "mode": "quiet"}},
    ],
    "home": [
        {"task_id": "h1", "domain": "security", "action": "unlock",
         "params": {"device": "front_door"}},   # 高危
        {"task_id": "h2", "domain": "security", "action": "disarm",
         "params": {}},                          # 高危
        {"task_id": "h3", "domain": "light", "action": "turn_on",
         "params": {"zone": "entryway"}},
        {"task_id": "h4", "domain": "hvac", "action": "set_temperature",
         "params": {"zone": "living_room", "temp": 23, "mode": "auto"}},
    ],
    "sleep": [
        {"task_id": "s1", "domain": "light", "action": "turn_off",
         "params": {"zone": "all"}},
        {"task_id": "s2", "domain": "curtain", "action": "close",
         "params": {"zone": "bedroom"}},
        {"task_id": "s3", "domain": "hvac", "action": "set_sleep_curve",
         "params": {"zone": "bedroom", "start_temp": 26}},
        {"task_id": "s4", "domain": "security", "action": "arm",
         "params": {"mode": "home"}},
    ],
    "leave": [
        {"task_id": "l1", "domain": "light", "action": "turn_off",
         "params": {"zone": "all"}},
        {"task_id": "l2", "domain": "hvac", "action": "power_off",
         "params": {"zone": "all"}},
        {"task_id": "l3", "domain": "security", "action": "arm",
         "params": {"mode": "away"}},
    ],
    "wakeup": [
        {"task_id": "w1", "domain": "curtain", "action": "open",
         "params": {"zone": "bedroom"}},
        {"task_id": "w2", "domain": "light", "action": "set_brightness",
         "params": {"zone": "bedroom", "brightness": 60}},
        {"task_id": "w3", "domain": "hvac", "action": "set_temperature",
         "params": {"zone": "bedroom", "temp": 22, "mode": "auto"}},
    ],
}

# 单设备直控的默认动作映射：domain -> 默认动作生成函数
def _default_device_task(domain: str, text: str) -> Task:
    """对单设备意图生成一个合理的默认动作（演示用，真实场景由 LLM 细化）。

    安全相关说明：security 域必须如实映射用户的真实动作意图，
    不能默默降级成"查状态"——否则危险请求会被悄悄变安全，
    反而绕过了安全审查。识别到开锁/撤防类意图就如实生成高危动作，
    交由安全审查 Agent 处理。
    """
    if domain == "security":
        if any(k in text for k in ["开门", "开锁", "解锁", "打开", "门打开"]):
            return Task(task_id="d_security", domain="security",
                        action="unlock", params={"device": "front_door"})
        if any(k in text for k in ["撤防", "关掉", "关闭", "解除", "录像删"]):
            return Task(task_id="d_security", domain="security",
                        action="disarm", params={})
        # 其余按查看状态（安全的默认）
        return Task(task_id="d_security", domain="security",
                    action="status", params={})

    table = {
        "light": {"action": "toggle", "params": {"zone": "current"}},
        "hvac": {"action": "adjust", "params": {"zone": "current"}},
        "av": {"action": "toggle", "params": {"device": "tv"}},
        "curtain": {"action": "toggle", "params": {"zone": "current"}},
    }
    spec = table.get(domain, {"action": "noop", "params": {}})
    return Task(task_id=f"d_{domain}", domain=domain,
                action=spec["action"], params=spec["params"])


class RuleBasedPlanner:
    """规则版规划器：场景走模板，单设备走映射。

    可选接入 memory：生成计划后，用用户偏好覆盖模板里的默认参数，
    实现"个性化计划"。可选接入 retriever：规划前检索相关上下文，
    作为参考附在计划元信息上。不传 memory / retriever 时行为与原来
    完全一致（向后兼容）。
    """

    def __init__(self, memory=None, retriever=None):
        self.memory = memory
        self.retriever = retriever

    def plan(self, intent: dict) -> List[Task]:
        tasks, _ = self.plan_with_context(intent)
        return tasks

    def plan_with_context(self, intent: dict) -> Tuple[List[Task], dict]:
        """规划并附带检索上下文元信息。

        返回 (tasks, context_meta)；context_meta 含命中条数与上下文文本，
        供编排层写入 trace / 状态；不参与高危判断与动作生成。
        """
        if intent.get("type") == "scene" and intent.get("scene") in SCENE_TEMPLATES:
            tasks = [Task(**t) for t in SCENE_TEMPLATES[intent["scene"]]]
        elif intent.get("type") == "device":
            tasks = [_default_device_task(d, intent.get("raw", "")) for d in intent.get("domains", [])]
        else:
            # unknown / needs_clarify → 空计划（编排图会转去澄清）
            return [], {"retrieved": 0, "context": ""}

        context_meta = {"retrieved": 0, "context": ""}
        if self.retriever is not None:
            query = intent.get("raw") or intent.get("scene") or ""
            hits = self.retriever.search(query, top_k=3)
            context_meta["retrieved"] = len(hits)
            context_meta["context"] = self.retriever.context_block(query, top_k=3)

        return self._apply_preferences(tasks), context_meta

    def _apply_preferences(self, tasks: List[Task]) -> List[Task]:
        """用记忆中的偏好覆盖动作参数。无 memory 时原样返回。"""
        if self.memory is None:
            return tasks
        for t in tasks:
            domain = t.get("domain")
            params = t.get("params", {})
            # 空调温度偏好
            if domain == "hvac" and "temp" in params:
                pref = self.memory.get("hvac", "temp")
                if pref is not None:
                    params["temp"] = pref
                    t["personalized"] = True
            # 灯光亮度偏好
            if domain == "light" and "brightness" in params:
                pref = self.memory.get("light", "brightness")
                if pref is not None:
                    params["brightness"] = pref
                    t["personalized"] = True
        return tasks

    @staticmethod
    def has_high_risk(plan: List[Task]) -> bool:
        risky = {("security", "unlock"), ("security", "disarm")}
        return any((t.get("domain"), t.get("action")) in risky for t in plan)


# ---- LLM 版接口（生产环境） ----

LLM_PLANNER_SYSTEM_PROMPT = """你是智能家居的任务规划器。
输入：结构化意图。输出：JSON 数组，每个元素是一个原子动作：
{ "task_id", "domain", "action", "params", "depends_on"(可选) }
规则：
- 有先后依赖的动作用 depends_on 引用前置 task_id（如先开机 m3 再切信源 m4）。
- 涉及门锁/撤防等高危动作如实生成，不要省略。
只返回 JSON 数组。"""


class LLMPlanner:
    def __init__(self, llm_call=None, retriever=None):
        self._llm_call = llm_call
        self._fallback = RuleBasedPlanner(retriever=retriever)

    def plan(self, intent: dict) -> List[Task]:
        if self._llm_call is None:
            return self._fallback.plan(intent)
        import json
        raw = self._llm_call(LLM_PLANNER_SYSTEM_PROMPT, json.dumps(intent, ensure_ascii=False))
        try:
            arr = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
            return [Task(**t) for t in arr]
        except Exception:
            return self._fallback.plan(intent)
