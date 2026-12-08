"""FastAPI 服务：把编排器暴露为 HTTP 接口（可选组件）。

运行：
    pip install fastapi uvicorn
    uvicorn smarthome_orchestrator.api.server:app --reload

POST /command  { "text": "我要看电影", "confirmed": false }
"""
from __future__ import annotations

try:
    from fastapi import FastAPI
    from pydantic import BaseModel
except Exception:  # 未装 fastapi 时不阻塞其它模块导入
    FastAPI = None  # type: ignore
    BaseModel = object  # type: ignore

from ..core.graph import Orchestrator

_orc = Orchestrator()


if FastAPI is not None:
    app = FastAPI(title="SmartHome Orchestrator", version="1.5.2")

    class Command(BaseModel):
        text: str
        confirmed: bool = False

    @app.get("/health")
    def health():
        return {"status": "ok", "backend": _orc.backend}

    @app.post("/command")
    def command(cmd: "Command"):
        state = _orc.run(cmd.text, confirmed=cmd.confirmed)
        results = state.get("results", [])
        return {
            "response": state.get("response"),
            "intent": state.get("intent"),
            "needs_confirm": state.get("needs_confirm"),
            "plan_size": len(state.get("plan", [])),
            "executed": {
                "ok": sum(1 for r in results if r.get("status") == "ok"),
                "failed": sum(1 for r in results if r.get("status") == "failed"),
            },
            "trace": state.get("trace", []),
        }
else:
    app = None
