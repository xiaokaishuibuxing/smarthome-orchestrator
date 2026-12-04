"""MCP stdio 演示客户端：子进程启动 server.py，依次调用 tools/list 与 tools/call。

纯标准库实现，无需官方 MCP SDK。运行：
    python -m smarthome_orchestrator.mcp.demo_client

流程：
  1. 启动子进程运行 `smarthome_orchestrator.mcp.server`；
  2. 发送 tools/list，打印工具清单；
  3. 发送普通灯光亮度调用；
  4. 发送高危开锁调用（仅登记，回到编排层确认，不在本层放行）；
  5. 逐行读取 JSON-RPC 响应并打印。
"""
from __future__ import annotations

import json
import subprocess
import sys
from typing import Any, Dict, Optional

SERVER_MODULE = "smarthome_orchestrator.mcp.server"


def _send(proc: subprocess.Popen, message: Dict[str, Any]) -> None:
    proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")  # type: ignore[union-attr]
    proc.stdin.flush()  # type: ignore[union-attr]


def _read(proc: subprocess.Popen) -> Optional[Dict[str, Any]]:
    line = proc.stdout.readline()  # type: ignore[union-attr]
    if not line:
        return None
    return json.loads(line)


def run() -> None:
    proc = subprocess.Popen(
        [sys.executable, "-m", SERVER_MODULE],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

    # 1. tools/list
    _send(proc, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    list_resp = _read(proc)
    print("=== tools/list 响应 ===")
    print(json.dumps(list_resp, ensure_ascii=False, indent=2))

    # 2. 普通工具调用：灯光亮度
    _send(proc, {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {
            "name": "light.set_brightness",
            "arguments": {"zone": "living_room", "brightness": 40},
        },
    })
    light_resp = _read(proc)
    print("\n=== tools/call：灯光亮度（普通工具）===")
    print(json.dumps(light_resp, ensure_ascii=False, indent=2))

    # 3. 高危工具调用：开锁（MCP 层不放行，回编排层确认）
    _send(proc, {
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {
            "name": "security.unlock",
            "arguments": {"device": "front_door"},
        },
    })
    unlock_resp = _read(proc)
    print("\n=== tools/call：开锁（高危，仅登记待确认）===")
    print(json.dumps(unlock_resp, ensure_ascii=False, indent=2))

    proc.terminate()
    proc.wait(timeout=5)


if __name__ == "__main__":
    run()
