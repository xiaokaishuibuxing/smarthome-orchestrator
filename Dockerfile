# SmartHome Orchestrator 镜像
# 核心 demo / eval 只依赖 Python 标准库；LangGraph、FastAPI、Uvicorn 为可选增强，
# 未安装时自动回退到内置等价执行器（见 requirements.txt 注释）。

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖，利用层缓存；requirements 内可选依赖不强制安装系统级编排框架
COPY smarthome_orchestrator/requirements.txt ./smarthome_orchestrator/requirements.txt
RUN pip install -r smarthome_orchestrator/requirements.txt

# 复制项目代码；生产模式代码以镜像内 COPY 为准，compose 不挂源码卷
COPY smarthome_orchestrator/ ./smarthome_orchestrator/
COPY eval_safety.py test_persistence.py test_upgrades.py ./

# 运行时数据目录：SQLite 库、偏好 JSON、trace JSONL
# 对应宿主机 ~/.smarthome；compose 用命名卷挂载到该路径
RUN mkdir -p /home/appuser/.smarthome
RUN useradd --create-home --uid 1000 appuser && chown -R appuser /app /home/appuser
USER appuser

# 默认：启动可观测面板；指令接口（api.server）作为可选 profile
EXPOSE 8000

CMD ["uvicorn", "smarthome_orchestrator.observability.dashboard:app", "--host", "0.0.0.0", "--port", "8000"]
