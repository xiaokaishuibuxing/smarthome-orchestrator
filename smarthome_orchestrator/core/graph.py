"""编排状态图：把意图理解 → 规划 → (安全确认) → 分发 → 汇总 串成图。

优先使用 LangGraph（若已安装）；否则降级到一个等价的轻量执行器，
保证项目在任何环境都能 `python -m smarthome_orchestrator.demo` 跑通。
两条路径的节点函数完全一致，业务逻辑只写一遍。

v1.5.0 新增：
- thread_id：请求线程标识，同一会话/同一恢复链路共用。
- checkpoint：节点边界检查点，记录已完成节点与计划/结果快照，供中断后恢复。
- error 短路：上游节点异常或计划非法时记录 error，不再分发后续动作。
"""
from __future__ import annotations

import uuid
from typing import Callable, Dict, List, Optional

from .intent import RuleBasedIntent
from .planner import RuleBasedPlanner
from .state import HomeState, TaskResult, new_state
from ..agents.base import BaseWorker
from ..agents.registry import build_registry
from ..devices.device_layer import build_mock_device_layer


# ---------- 节点函数（业务逻辑，框架无关） ----------

class Nodes:
    def __init__(self, registry: Dict[str, BaseWorker],
                 intent_parser=None, planner=None, memory=None, reviewer=None,
                 retriever=None):
        self.registry = registry
        self.intent_parser = intent_parser or RuleBasedIntent()
        self.memory = memory
        # 规划器接入记忆与可选检索器；检索上下文只作参考，不参与高危判断
        self.planner = planner or RuleBasedPlanner(memory=memory, retriever=retriever)
        # 安全审查 Agent
        from ..agents.safety_reviewer import SafetyReviewer
        self.reviewer = reviewer or SafetyReviewer()

    def understand(self, state: HomeState) -> dict:
        text = state["user_input"]
        intent = self.intent_parser.parse(text)
        trace = state.get("trace", []) + [f"intent={intent.get('type')}/{intent.get('scene')}"]
        # 偏好学习：只在用户显式表达时写入记忆
        out = {"intent": intent}
        if self.memory is not None:
            from .intent import extract_preference
            pref = extract_preference(text)
            if pref:
                self.memory.remember(pref["domain"], pref["key"], pref["value"])
                intent["learned_preference"] = pref
                trace.append(f"learned_pref={pref['domain']}.{pref['key']}={pref['value']}")
        out["trace"] = trace
        return out

    def plan(self, state: HomeState) -> dict:
        intent = state["intent"]
        plan, context_meta = self.planner.plan_with_context(intent)
        high_risk = bool(intent.get("high_risk")) or RuleBasedPlanner.has_high_risk(plan)
        personalized = any(t.get("personalized") for t in plan)
        tr = state.get("trace", []) + [f"plan={len(plan)} tasks, high_risk={high_risk}"]
        if context_meta.get("retrieved"):
            tr.append(f"retrieved={context_meta['retrieved']}")
        if personalized:
            tr.append("personalized=True")
        out: dict = {
            "plan": plan,
            "needs_confirm": high_risk and not state.get("confirmed", False),
            "trace": tr,
        }
        if context_meta:
            out["retrieval"] = context_meta
        return out

    def review(self, state: HomeState) -> dict:
        """安全审查节点：独立复核计划，输出 approve/confirm/reject。"""
        verdict = self.reviewer.review(state.get("plan", []), state["intent"].get("raw", ""))
        tr = state.get("trace", []) + [f"review={verdict['verdict']}"]
        out = {"review": verdict, "trace": tr}
        # 审查结果覆盖 needs_confirm：reject 直接拦、confirm 要确认、approve 放行
        if verdict["verdict"] == "reject":
            out["rejected"] = True
            out["needs_confirm"] = False
        elif verdict["verdict"] == "confirm":
            out["needs_confirm"] = not state.get("confirmed", False)
        else:
            out["needs_confirm"] = False
        return out

    def confirm_gate(self, state: HomeState) -> dict:
        # 真实产品里这里会回到用户侧等待确认；
        # 演示中，confirmed 由调用方预先传入（模拟用户已点"确认"）。
        return {"trace": state.get("trace", []) + ["awaiting_confirm"]}

    def dispatch(self, state: HomeState) -> dict:
        """按依赖顺序执行。无依赖的可并行，这里用拓扑序顺序执行以保持确定性。

        上游已记录 error（计划非法/节点异常）时短路：不再分发后续动作。
        """
        if state.get("error"):
            return {"results": [],
                    "trace": state.get("trace", []) + ["dispatch=skipped:upstream_error"]}
        plan = state.get("plan", [])
        ordered = _topo_sort(plan)
        results: List[TaskResult] = []
        for task in ordered:
            worker = self.registry.get(task.get("domain"))
            if worker is None:
                results.append(TaskResult(task_id=task.get("task_id", ""),
                                          domain=task.get("domain", "?"),
                                          status="skipped", reason="no worker"))
                continue
            res = worker.execute(task)
            results.append(res)
        return {"results": results,
                "trace": state.get("trace", []) + [f"dispatched={len(results)}"]}

    def summarize(self, state: HomeState) -> dict:
        results = state.get("results", [])
        ok = [r for r in results if r.get("status") == "ok"]
        failed = [r for r in results if r.get("status") == "failed"]
        intent = state.get("intent", {})
        review = state.get("review", {})

        # 上游错误短路：优先告知系统侧原因，不展示残缺计划
        if state.get("error"):
            err = state["error"]
            resp = f"⚠️ 流程在 {err.get('stage', '?')} 阶段中断：{err.get('reason', '未知错误')}，未执行后续动作。"
        # 安全审查拒绝：最高优先级，明确告知原因
        elif state.get("rejected"):
            resp = "⚠️ " + review.get("reason", "出于安全考虑，该操作已被拒绝。")
        elif intent.get("needs_clarify"):
            resp = "我不太确定你想做什么，可以说得具体一点吗？比如\u201c我要看电影\u201d或\u201c把客厅灯调暗\u201d。"
        elif not results:
            resp = "没有可执行的动作。"
        elif not failed:
            scene = intent.get("scene") or "操作"
            tail = "（已按你的偏好调整）" if any(t.get("personalized") for t in state.get("plan", [])) else ""
            resp = f"已为你完成{_scene_cn(scene)}，共 {len(ok)} 个设备动作 ✓{tail}"
        else:
            fail_domains = "、".join(sorted({r.get("domain", "?") for r in failed}))
            resp = (f"已完成 {len(ok)} 项，但有 {len(failed)} 项未成功"
                    f"（{fail_domains} 设备未响应）。其余已按计划执行，"
                    f"你可以稍后重试未完成的部分。")
        return {"response": resp,
                "trace": state.get("trace", []) + ["summarized"]}


def _scene_cn(scene: str) -> str:
    return {"movie": "观影模式", "home": "回家模式", "sleep": "睡眠模式",
            "leave": "离家模式", "wakeup": "起床模式"}.get(scene, scene)


def _topo_sort(plan: List[dict]) -> List[dict]:
    """对带 depends_on 的任务做拓扑排序，保证依赖先执行。"""
    by_id = {t.get("task_id"): t for t in plan}
    visited, ordered = set(), []

    def visit(t):
        tid = t.get("task_id")
        if tid in visited:
            return
        for dep in t.get("depends_on", []):
            if dep in by_id:
                visit(by_id[dep])
        visited.add(tid)
        ordered.append(t)

    for t in plan:
        visit(t)
    return ordered


# ---------- 路由 ----------

def _route_after_review(state: HomeState) -> str:
    """审查后路由：拒绝→直接汇总；需确认→确认；否则→执行。"""
    if state.get("rejected") or state.get("error"):
        return "summarize"
    return "confirm" if state.get("needs_confirm") else "dispatch"


# ---------- 编排器：优先 LangGraph，否则轻量执行器 ----------

class Orchestrator:
    def __init__(self, registry=None, intent_parser=None, planner=None,
                 device_layer=None, memory=None, reviewer=None, retriever=None,
                 audit_repo=None, history_repo=None, user_id="default",
                 thread_id: Optional[str] = None):
        device_layer = device_layer or build_mock_device_layer()
        self.registry = registry or build_registry(device_layer)
        self.nodes = Nodes(self.registry, intent_parser, planner,
                           memory=memory, reviewer=reviewer, retriever=retriever)
        self.audit_repo = audit_repo        # 可选：审计日志仓储
        self.history_repo = history_repo      # 可选：请求历史仓储
        self.user_id = user_id
        self.thread_id = thread_id or uuid.uuid4().hex[:12]
        self._app = self._try_build_langgraph()

    def _try_build_langgraph(self):
        try:
            from langgraph.graph import StateGraph, END
        except Exception:
            return None  # 未安装 LangGraph → 用 fallback

        g = StateGraph(HomeState)
        g.add_node("understand", self.nodes.understand)
        g.add_node("plan", self.nodes.plan)
        g.add_node("review", self.nodes.review)
        g.add_node("confirm", self.nodes.confirm_gate)
        g.add_node("dispatch", self.nodes.dispatch)
        g.add_node("summarize", self.nodes.summarize)
        g.set_entry_point("understand")
        g.add_edge("understand", "plan")
        g.add_edge("plan", "review")
        g.add_conditional_edges("review", _route_after_review,
                                {"confirm": "confirm", "dispatch": "dispatch", "summarize": "summarize"})
        g.add_edge("confirm", "dispatch")
        g.add_edge("dispatch", "summarize")
        g.add_edge("summarize", END)
        return g.compile()

    @staticmethod
    def _checkpoint(state: HomeState, node: str) -> None:
        """记录节点边界检查点：已完成节点 + 计划/结果/意图/审查快照。"""
        cp = dict(state.get("checkpoint") or {})
        completed = list(cp.get("completed_nodes", []))
        if node not in completed:
            completed.append(node)
        cp["completed_nodes"] = completed
        cp["plan"] = state.get("plan", [])
        cp["results"] = state.get("results", [])
        cp["intent"] = state.get("intent", {})
        cp["review"] = state.get("review", {})
        state["checkpoint"] = cp

    def _try_resume(self, state: HomeState, trace=None) -> bool:
        """检查点恢复（v1.5.0 修复：恢复不再重复执行动作）。

        当检查点显示 dispatch 已完成（无论 summarize 是否完成）时，
        从检查点还原计划/结果/意图/审查，跳过已执行的分发，直接汇总。
        返回 True 表示已按恢复路径处理，run 不再重跑整张图。
        dispatch 之前的中断仍按整图重跑——understand/plan/review 均为
        幂等节点，不会重复下发设备动作。
        """
        cp = state.get("checkpoint") or {}
        completed = set(cp.get("completed_nodes", []))
        if "dispatch" not in completed:
            return False
        state["plan"] = list(cp.get("plan", []))
        state["results"] = list(cp.get("results", []))
        state["intent"] = dict(cp.get("intent", {}))
        state["review"] = dict(cp.get("review", {}))
        state["trace"] = state.get("trace", []) + ["resumed_from_checkpoint"]
        out = self.nodes.summarize(state)
        state.update(out)
        self._checkpoint(state, "summarize")
        self._fill_trace(trace, state)
        return True

    def run(self, user_input: str, confirmed: bool = False, trace=None,
            thread_id: Optional[str] = None, checkpoint: Optional[dict] = None) -> HomeState:
        """执行一次请求。

        thread_id 缺省时复用 Orchestrator 初始化时的标识；checkpoint 可传入
        上次保存的检查点，从中断节点继续。可选传入 trace 以收集全链路轨迹。
        """
        state = new_state(user_input, confirmed=confirmed,
                          thread_id=thread_id or self.thread_id)
        if checkpoint:
            state["checkpoint"] = checkpoint
            # 恢复路径：dispatch 已完成时直接汇总，不重跑整图、不重复执行动作
            if self._try_resume(state, trace):
                self._persist(state, trace)
                return state
        if self._app is not None:
            # LangGraph 路径：整体计时（节点级细分由 fallback 路径展示）
            try:
                if trace is not None:
                    sp = trace.span("graph")
                    out = self._app.invoke(state)
                    sp.end("ok", f"{len(out.get('plan', []))} tasks")
                    self._fill_trace(trace, out)
                    self._persist(out, trace)
                    self._checkpoint(out, "summarize")
                    return out
                out = self._app.invoke(state)
                self._persist(out, None)
                self._checkpoint(out, "summarize")
                return out
            except Exception as exc:
                state["error"] = {"stage": "graph", "reason": str(exc)}
                self._persist(state, trace)
                return state
        out = self._run_fallback(state, trace=trace)
        self._persist(out, trace)
        return out

    def _persist(self, state: HomeState, trace) -> None:
        """把审计与历史写入数据库（仅在配置了仓储时）。"""
        # 审计：只要涉及高危动作或被审查处理，就留痕（append-only）
        if self.audit_repo is not None:
            review = state.get("review", {})
            verdict = review.get("verdict")
            high_risk_actions = [t.get("action") for t in state.get("plan", [])
                                 if (t.get("domain"), t.get("action")) in
                                 {("security", "unlock"), ("security", "disarm")}]
            if verdict in ("confirm", "reject") or high_risk_actions:
                executed = bool(state.get("results")) and not state.get("rejected") \
                           and not state.get("needs_confirm")
                self.audit_repo.record(
                    user_id=self.user_id,
                    user_input=state.get("user_input", ""),
                    action="、".join(high_risk_actions) or None,
                    verdict=verdict or "n/a",
                    executed=executed,
                    reason=review.get("reason", ""),
                )
        # 历史：有 trace 才写（trace 里有完整链路）；持久化 thread_id 与检查点
        if self.history_repo is not None and trace is not None:
            try:
                self.history_repo.save(
                    trace.to_dict(), user_id=self.user_id,
                    thread_id=state.get("thread_id"),
                    checkpoint=state.get("checkpoint"),
                )
            except Exception:
                pass

    def _run_fallback(self, state: HomeState, trace=None) -> HomeState:
        """无 LangGraph 时的等价执行：手动按图走一遍（含审查节点）。

        若传入 trace，则为每个节点记录一个 span（节点级可观测）。
        节点异常写入 error 并短路，不再执行后续节点。
        """
        def step(node_name, fn, allow_after_error: bool = False):
            if state.get("error") and not allow_after_error:
                return
            try:
                if trace is None:
                    state.update(fn(state))
                else:
                    sp = trace.span(node_name)
                    state.update(fn(state))
                    sp.end("ok", _node_detail(node_name, state))
            except Exception as exc:
                state["error"] = {"stage": node_name, "reason": str(exc)}
                if trace is not None:
                    trace.spans[-1].end("error", str(exc))
                return
            self._checkpoint(state, node_name)

        step("understand", self.nodes.understand)
        step("plan", self.nodes.plan)
        step("review", self.nodes.review)
        if state.get("rejected") or state.get("error"):
            step("summarize", self.nodes.summarize, allow_after_error=True)
            self._fill_trace(trace, state)
            return state
        if state.get("needs_confirm"):
            step("confirm", self.nodes.confirm_gate)
            if not state.get("confirmed"):
                state["response"] = _pending_confirm_msg(state)
                self._fill_trace(trace, state)
                return state
        step("dispatch", self.nodes.dispatch)
        step("summarize", self.nodes.summarize)
        self._fill_trace(trace, state)
        return state

    @staticmethod
    def _fill_trace(trace, state):
        if trace is None:
            return
        trace.verdict = state.get("review", {}).get("verdict")
        trace.scene = state.get("intent", {}).get("scene")
        trace.retrieval = state.get("retrieval")
        status = "rejected" if state.get("rejected") else ("error" if state.get("error") else "ok")
        trace.finish(response=state.get("response", ""), status=status)

    @property
    def backend(self) -> str:
        return "langgraph" if self._app is not None else "fallback"


def _node_detail(node: str, state: HomeState) -> str:
    """为每个节点生成一句简短的 span 描述，供面板展示。"""
    if node == "understand":
        i = state.get("intent", {})
        return f"type={i.get('type')} scene={i.get('scene')}"
    if node == "plan":
        return f"{len(state.get('plan', []))} 个动作"
    if node == "review":
        return state.get("review", {}).get("verdict", "")
    if node == "dispatch":
        rs = state.get("results", [])
        ok = sum(1 for r in rs if r.get("status") == "ok")
        return f"{ok}/{len(rs)} 成功"
    if node == "summarize":
        return "完成"
    return ""


def _pending_confirm_msg(state: HomeState) -> str:
    risky = [t for t in state.get("plan", [])
             if t.get("domain") == "security" and t.get("action") in ("unlock", "disarm")]
    actions = "、".join(t.get("action") for t in risky) or "高危操作"
    return (f"这个操作包含安全动作（{actions}），出于安全考虑需要你确认后才会执行。"
            f"确认请回复\u201c确认\u201d。")
