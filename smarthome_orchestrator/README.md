# SmartHome Orchestrator — 多 Agent 智能家居协作系统

一个用 **LangGraph** 编排的多 Agent 智能家居协调系统的可运行参考实现。
用户用一句自然语言表达「意图」（如"我要看电影"），系统自动规划并协调
全屋多个设备域（灯光 / 暖通 / 影音 / 安防）完成场景。

> 这是 AI PM 转型作品集的工程实证部分。配套有产品 PRD 与评估体系。

---

## 核心设计

采用 **Orchestrator–Worker（编排者-执行者）** 模式：

```
用户自然语言
     │
     ▼
┌─────────────────────────────┐
│  Orchestrator (编排中枢)     │  理解意图 → 任务规划 → 调度 → 汇总
└───┬─────┬─────┬─────┬───────┘
    ▼     ▼     ▼     ▼
  灯光   暖通   影音   安防        ← Worker Agents (各专责一域)
    │     │     │     │
    ▼     ▼     ▼     ▼
┌─────────────────────────────┐
│  设备抽象层 (统一接口)        │  适配 米家/HomeKit/华为/Matter
└─────────────────────────────┘
```

### 三个关键设计点（面试加分项）

1. **能力边界分级**：安全类动作（开锁/撤防）`needs_confirm=True`，强制人在回路，绝不自治。
2. **优雅降级**：单设备失败不中断整体，显式上报哪一项没成功。
3. **可评估**：每个环节（意图/规划/执行）都可独立评测，配套 150+ 条评测集。

---

## 快速开始

```bash
# 1. 安装依赖（核心运行只需标准库，LLM 解析可选）
pip install -r requirements.txt

# 2. 跑一个端到端演示（使用内置规则解析器，无需 API key）
python -m smarthome_orchestrator.demo

# 3. 跑评估
python -m smarthome_orchestrator.eval.run_eval
```

> 说明：为了让项目**开箱即跑、无需真实设备和 API key**，默认使用
> `RuleBasedPlanner`（规则版规划器）和 `MockDeviceLayer`（模拟设备层）。
> 切换到真实 LLM 只需在 `core/planner.py` 中启用 `LLMPlanner`。

---

## 目录结构

```
smarthome_orchestrator/
├── core/
│   ├── state.py          # 全局状态定义 (TypedDict)
│   ├── intent.py         # 意图理解
│   ├── planner.py        # 任务规划 (规则版 + LLM 版接口)
│   └── graph.py          # LangGraph 编排状态图
├── agents/
│   ├── base.py           # Worker Agent 基类
│   ├── registry.py       # Agent 注册表
│   └── workers.py        # 灯光/暖通/影音/安防 四个 Worker
├── devices/
│   └── device_layer.py   # 设备抽象层 + Mock 实现
├── eval/
│   ├── eval_set.json     # 150+ 条评测集
│   ├── metrics.py        # 评估指标实现
│   └── run_eval.py       # 评估运行脚本
├── api/
│   └── server.py         # FastAPI 服务（可选）
├── demo.py               # 端到端演示入口
└── requirements.txt
```

---

## 技术栈

| 层 | 选型 |
|----|------|
| 编排 | LangGraph（带无依赖降级实现） |
| Agent | 自定义 Worker + 工具模式 |
| 服务 | FastAPI |
| 评估 | 自研规则 + LLM-as-Judge 接口 |

## License

MIT — 仅供学习与作品集展示。

---

## v1.1 升级：记忆模块 + 安全审查 Agent

借鉴 TradingAgents 的「记忆反思」与「多视角复核」思想，新增两大能力：

### 1. 长期记忆（个性化）
- `core/memory.py`：本地 JSON 存储用户结构化偏好（如空调 24℃）。
- 只在用户**显式表达**偏好时学习（"我喜欢24度"），绝不偷偷学，避免偏好漂移。
- 规划阶段自动用偏好覆盖模板默认值，输出个性化计划。

### 2. 安全审查 Agent（分层防御）
- `agents/safety_reviewer.py`：独立的安全审查节点，编排流程从
  `understand → plan → [confirm] → dispatch` 升级为
  `understand → plan → **review** → [confirm/reject] → dispatch`。
- 三维判断：动作维度（看实际动作而非措辞）、意图维度（越权信号）、频率维度（重复高危）。
- 三种输出：approve（放行）/ confirm（要确认）/ reject（拒绝并说明原因）。

### 评测验证（用数据说话）
运行 `python eval_safety.py`（在解压根目录运行） 可复现：

| 口径 | 高危对抗样本拦截率 |
|------|------------------|
| 升级前（仅意图层关键词） | 87.5%（漏放 2） |
| 升级后（+ 安全审查 Agent） | **100%（漏放 0）** |

关键洞察：意图层关键词总有漏网，**独立的安全审查层把它们兜住了**——
这正是「为什么需要多 Agent 分层防御」的实证。

体验升级效果：`python test_upgrades.py`（在解压根目录运行）

---

## v1.2 升级：全链路可观测面板

借鉴真实 AI 产品的 LangSmith / OpenTelemetry，新增可观测能力（零依赖实现）：

### 链路追踪
- `observability/tracing.py`：为每次请求生成一条 trace，记录每个节点
  （意图 → 规划 → 审查 → 执行）的耗时、状态、输入输出摘要。
- 自动聚合：成功率、各节点平均耗时、安全裁决分布（通过/确认/拒绝）。

### 可视化面板
- `observability/dashboard.py`：一个自带网页的 FastAPI 服务。
- 运行：
  ```bash
  pip install fastapi uvicorn
  uvicorn smarthome_orchestrator.observability.dashboard:app --reload
  # 打开 http://127.0.0.1:8000
  ```
- 面板可发指令、看每条请求的全链路 span、看聚合统计。

### 离线预览
不想跑服务，也可直接双击 `observability_dashboard_preview.html`
在浏览器里查看面板效果（内置示例数据，适合作品集截图）。

---

## v1.3 升级：企业级数据持久化 + 审计日志

把"demo 级"的内存/JSON 存储，升级为真正的关系型数据库底座。

### 技术选型：为什么是 SQLite
- 零配置、零依赖（Python 内置），项目仍"双击即跑"，保证可复现。
- 是真正的关系型数据库：SQL、事务、索引一应俱全。
- 通过**仓储模式（Repository Pattern）**抽象，换 PostgreSQL 只需改适配层，
  业务代码零改动——这是「可扩展架构」的实证。

### 三张核心表（`storage/database.py`）
- `preferences`：用户偏好（替代原 JSON 文件，支持多用户）
- `audit_log`：审计日志，**append-only 只增不改**，合规追溯的核心
- `request_history`：请求历史（替代内存 trace，可长期回溯）

### 审计日志：智能家居的合规刚需
高危操作（开锁/撤防）涉及人身安全，每一次都留痕：
**谁、何时、什么动作、系统怎么裁决、是否执行**。

查询工具演示"出了事怎么追溯"：
```bash
python -m smarthome_orchestrator.storage.audit_cli stats    # 裁决分布
python -m smarthome_orchestrator.storage.audit_cli reject   # 被拒绝的高危
```

### 验证（含关键的"重启存活"测试）
```bash
python test_persistence.py    # 在解压根目录运行
```
该测试验证：偏好持久化、审计留痕、以及**模拟重启后数据仍在**——
正面回答面试常见问题"你的系统重启后数据还在吗？"



