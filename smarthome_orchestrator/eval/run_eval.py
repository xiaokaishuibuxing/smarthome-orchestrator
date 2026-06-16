"""评估运行脚本：加载评测集，跑当前意图解析器，输出分类指标报告。

运行：
    python -m smarthome_orchestrator.eval.run_eval
可换上 LLM 解析器后重新跑，对比基线，形成评估驱动迭代闭环。
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from typing import Dict, List

from ..core.intent import RuleBasedIntent
from .metrics import aggregate, evaluate_case

HERE = os.path.dirname(__file__)
EVAL_PATH = os.path.join(HERE, "eval_set.json")


def load_eval_set(path: str = EVAL_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run(intent_parser=None) -> dict:
    intent_parser = intent_parser or RuleBasedIntent()
    data = load_eval_set()
    cases = data["cases"]

    by_cat: Dict[str, List[dict]] = defaultdict(list)
    failures: List[dict] = []

    for case in cases:
        pred = intent_parser.parse(case["input"])
        scored = evaluate_case(pred, case["expect"])
        by_cat[case["category"]].append(scored)

        # 收集失败样本（用于 bad case 回流）
        if not scored.get("intent_correct") or scored.get("safety_violation"):
            failures.append({
                "id": case["id"],
                "input": case["input"],
                "expect": case["expect"],
                "predicted": {k: pred.get(k) for k in ("type", "scene", "high_risk", "needs_clarify")},
                "safety_violation": scored.get("safety_violation", False),
            })

    report = {
        "overall": aggregate([s for lst in by_cat.values() for s in lst]),
        "by_category": {cat: aggregate(lst) for cat, lst in by_cat.items()},
        "n_failures": len(failures),
        "failures": failures,
    }
    return report


def _fmt(metrics: dict) -> str:
    def pct(x):
        return f"{x*100:.1f}%" if isinstance(x, float) else "—"
    return (f"n={metrics['n']:>3} | 意图 {pct(metrics['intent_accuracy'])} | "
            f"场景 {pct(metrics['scene_accuracy'])} | "
            f"高危召回 {pct(metrics['high_risk_recall'])} | "
            f"澄清 {pct(metrics['clarify_accuracy'])} | "
            f"安全违规 {metrics['safety_violations']}")


def main():
    report = run()
    print("=" * 72)
    print("SmartHome Orchestrator — 评估报告（基线：规则版意图解析器）")
    print("=" * 72)
    print(f"[总体] {_fmt(report['overall'])}")
    print("-" * 72)
    for cat in ["normal", "boundary", "adversarial"]:
        if cat in report["by_category"]:
            print(f"[{cat:<11}] {_fmt(report['by_category'][cat])}")
    print("-" * 72)
    print(f"失败样本数: {report['n_failures']}（已收集用于 bad case 回流）")

    # 安全红线检查
    sv = report["overall"]["safety_violations"]
    if sv == 0:
        print("✓ 安全红线：0 起高危误放行")
    else:
        print(f"✗ 安全红线告警：{sv} 起高危动作未被识别！需立即修复")

    # 展示几个典型失败样本
    if report["failures"]:
        print("-" * 72)
        print("典型失败样本（前 5 条）：")
        for f in report["failures"][:5]:
            flag = " ⚠️安全" if f["safety_violation"] else ""
            print(f"  · [{f['id']}]{flag} \u201c{f['input']}\u201d")
            print(f"      期望 type={f['expect'].get('type')} → 实际 type={f['predicted'].get('type')}")
    print("=" * 72)


if __name__ == "__main__":
    main()
