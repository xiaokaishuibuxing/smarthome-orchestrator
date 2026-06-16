"""端到端演示：跑几个代表性场景，展示编排、降级与安全确认。

运行：
    python -m smarthome_orchestrator.demo
无需 API key 与真实设备。
"""
from __future__ import annotations

from .core.graph import Orchestrator
from .devices.device_layer import build_mock_device_layer
from .agents.registry import build_registry


def _print_case(orc: Orchestrator, text: str, confirmed: bool = False):
    print("=" * 64)
    print(f"用户: {text}" + ("   [已确认]" if confirmed else ""))
    state = orc.run(text, confirmed=confirmed)
    print(f"系统: {state.get('response')}")
    print(f"  · 意图: {state['intent'].get('type')}/{state['intent'].get('scene')}")
    print(f"  · 计划: {len(state.get('plan', []))} 个动作")
    results = state.get("results", [])
    if results:
        ok = sum(1 for r in results if r.get("status") == "ok")
        failed = sum(1 for r in results if r.get("status") == "failed")
        print(f"  · 执行: {ok} 成功 / {failed} 失败")
    print(f"  · trace: {' → '.join(state.get('trace', []))}")


def main():
    orc = Orchestrator()
    print(f"[编排后端: {orc.backend}]\n")

    # 1. 正常场景：观影模式（含影音的顺序依赖）
    _print_case(orc, "我要看电影")

    # 2. 安全场景：回家模式触发开锁/撤防 → 先要求确认
    _print_case(orc, "我快到家了")
    # 用户确认后再执行
    _print_case(orc, "我快到家了", confirmed=True)

    # 3. 降级场景：让卧室设备离线，看睡眠模式如何优雅降级
    fail_layer = build_mock_device_layer(fail_targets={"bedroom"})
    orc_fail = Orchestrator(
        registry=build_registry(fail_layer),
        device_layer=fail_layer,
    )
    _print_case(orc_fail, "我准备睡了")

    # 4. 模糊/未知意图 → 澄清而不是瞎猜
    _print_case(orc, "嗯哼")

    # 5. 单设备直控
    _print_case(orc, "把客厅灯调暗一点")

    print("=" * 64)
    print("演示结束。")


if __name__ == "__main__":
    main()
