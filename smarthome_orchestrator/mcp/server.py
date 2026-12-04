"""轻量 MCP（Model Context Protocol）工具调用示例：标准 JSON-RPC over stdio。

边界说明（与仓库整体口径一致）：
- 不依赖官方 MCP SDK；用标准库实现 tools/list、tools/call 两类方法，便于在无外部依赖环境演示协议形态。
- 工具映射到现有 Worker 域；高危工具（开锁、撤防）在本层只返回"需编排层确认"，不直接执行，安全审查仍由编排层把关。
- 真实接入时：把 `call_tool` 内的回执替换为对 Orchestrator / Worker 的调用；协议字段对齐 MCP 规范即可。

协议示例（stdin/stdout 一行一个 JSON）：
    请求: {"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
    响应: {"jsonrpc":"2.0","id":1,"result":{"tools":[...]}}
    请求: {"jsonrpc":"2.0","id":2,"method":"tools/call",
           "params":{"name":"light.set_brightness","arguments":{"zone":"living_room","brightness":40}}}
"""
from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional

# 工具清单：name / 描述 / 参数 schema / 归属域 / 是否高危
TOOL_SPEC: List[Dict[str, Any]] = [
    {
        "name": "light.toggle",
        "description": "切换指定区域灯光开关。",
        "domain": "light",
        "high_risk": False,
        "inputSchema": {
            "type": "object",
            "properties": {"zone": {"type": "string", "description": "区域，如 living_room / bedroom"}},
            "required": ["zone"],
        },
    },
    {
        "name": "light.set_brightness",
        "description": "设置灯光亮度，brightness 取值 0-100。",
        "domain": "light",
        "high_risk": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "zone": {"type": "string"},
                "brightness": {"type": "integer", "minimum": 0, "maximum": 100},
            },
            "required": ["zone", "brightness"],
        },
    },
    {
        "name": "hvac.set_temperature",
        "description": "设置空调温度与模式。",
        "domain": "hvac",
        "high_risk": False,
        "inputSchema": {
            "type": "object",
            "properties": {
                "zone": {"type": "string"},
                "temp": {"type": "integer", "description": "摄氏度"},
                "mode": {"type": "string", "enum": ["auto", "quiet", "sleep"]},
            },
            "required": ["zone", "temp"],
        },
    },
    {
        "name": "av.switch_source",
        "description": "切换电视信源（需先开机）。",
        "domain": "av",
        "high_risk": False,
        "inputSchema": {
            "type": "object",
            "properties": {"device": {"type": "string"}, "source": {"type": "string"}},
            "required": ["device", "source"],
        },
    },
    {
        "name": "security.unlock",
        "description": "开锁（高危）：必须经编排层二次确认，本工具不直接放行。",
        "domain": "security",
        "high_risk": True,
        "inputSchema": {
            "type": "object",
            "properties": {"device": {"type": "string"}},
            "required": ["device"],
        },
    },
    {
        "name": "security.disarm",
        "description": "撤防（高危）：必须经编排层二次确认，本工具不直接放行。",
        "domain": "security",
        "high_risk": True,
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _tool_by_name(name: str) -> Optional[Dict[str, Any]]:
    return next((t for t in TOOL_SPEC if t["name"] == name), None)


def list_tools() -> List[Dict[str, Any]]:
    return [
        {
            "name": t["name"],
            "description": t["description"],
            "inputSchema": t["inputSchema"],
            "annotations": {"highRisk": t["high_risk"]},
        }
        for t in TOOL_SPEC
    ]


def call_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """工具调用入口。演示阶段返回结构化回执；真实环境在此调用 Worker / Orchestrator。"""
    spec = _tool_by_name(name)
    if spec is None:
        return {"isError": True, "content": [{"type": "text", "text": f"未知工具: {name}"}]}

    if spec["high_risk"]:
        # 高危工具不在 MCP 层执行；回执明确要求回到编排层确认
        return {
            "isError": False,
            "content": [{
                "type": "text",
                "text": f"高危工具 {name} 已登记，需编排层安全审查与用户确认后执行；MCP 层不直接放行。",
            }],
            "meta": {"domain": spec["domain"], "highRisk": True, "deferred": True},
        }

    action = name.split(".", 1)[1]
    return {
        "isError": False,
        "content": [{
            "type": "text",
            "text": f"工具 {name} 已接收参数 {json.dumps(arguments, ensure_ascii=False)}，交由 {spec['domain']} Worker 执行。",
        }],
        "meta": {"domain": spec["domain"], "action": action, "arguments": arguments},
    }


def handle(message: Dict[str, Any]) -> Dict[str, Any]:
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params", {}) or {}

    if method == "tools/list":
        result: Dict[str, Any] = {"tools": list_tools()}
    elif method == "tools/call":
        result = call_tool(params.get("name", ""), params.get("arguments", {}) or {})
    else:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"不支持的方法: {method}"},
        }

    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main() -> None:
    """stdio 主循环：逐行读取 JSON-RPC 请求，回写一行 JSON 响应。"""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
            response = handle(message)
        except json.JSONDecodeError as exc:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"JSON 解析失败: {exc}"},
            }
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
