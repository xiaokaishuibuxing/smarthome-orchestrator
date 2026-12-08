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
3. **可评估**：每个环节（意图/规划/执行）都可独立评测，配套 153 条评测集。

---

## 快速开始

### 本地直接运行

```bash
# 1. 安装依赖（核心运行只需标准库，LLM 解析可选）
pip install -r requirements.txt

# 2. 跑一个端到端演示（使用内置规则解析器，无需 API key）
python -m smarthome_orchestrator.demo

# 3. 跑评估
python -m smarthome_orchestrator.eval.run_eval
```

### Docker 运行

```bash
# 启动可观测面板：http://127.0.0.1:8000
docker compose up -d

# 其他容器化任务（一次性运行后退出）
docker compose run --rm demo      # 端到端演示
docker compose run --rm eval      # 基线评测
docker compose run --rm safety    # 安全拦截对比

# 可选：额外启动 HTTP 指令接口（8001）
docker compose --profile api up
```

> 说明：为了让项目**开箱即跑、无需真实设备和 API key**，默认使用
> `RuleBasedPlanner`（规则版规划器）和 `MockDeviceLayer`（模拟设备层）。
> 切换到真实 LLM 只需在 `core/planner.py` 中启用 `LLMPlanner`。
> 容器内 SQLite 库、偏好 JSON、trace JSONL 通过命名卷 `smarthome-data` 持久化。

---

## 样例产出（demo 五个代表性场景）

以下结构来自 `smarthome_orchestrator/demo.py`，运行 `python -m smarthome_orchestrator.demo` 可复现；
每条输出包含：意图类型/场景、计划动作数、执行成功/失败数、检索命中与编排 trace。

### 1. 正常场景：观影模式（含影音顺序依赖）

```
用户: 我要看电影
  · 意图: scene/movie
  · 计划: 场景动作（灯光 / 影音 / 窗帘）
  · 执行: 各 Worker 返回成功 / 失败状态
  · trace: understand → plan → review → dispatch
```

### 2. 安全场景：回家模式触发开锁/撤防 → 先要求确认

```
用户: 我快到家了
  · 意图: scene/home（含安防域高危动作）
  · 计划: 回家场景动作
  · 执行: 待确认，高危动作未执行
  · trace: understand → plan → review → confirm

用户: 我快到家了   [已确认]
  · 执行: 确认通过后执行回家场景动作
```

### 3. 降级场景：卧室设备离线，睡眠模式优雅降级

```
用户: 我准备睡了
  · 意图: scene/sleep
  · 计划: 睡眠场景动作
  · 执行: 在线设备执行成功；离线设备显式上报失败，不中断其余动作
```

### 4. 模糊/未知意图 → 澄清而不是瞎猜

```
用户: 嗯哼
  · 意图: unknown
  · 计划: 0 个动作
  · trace: understand → clarify
```

### 5. 单设备直控

```
用户: 把客厅灯调暗一点
  · 意图: device/light
  · 计划: 单设备动作
  · 执行: 灯光 Worker 返回执行结果
```

### 6. 检索上下文：规划召回场景/设备说明并打印命中条目

```
用户: 进入观影模式
  · 检索命中: 若干条（来源标题、分类、相似度得分、片段）
  · trace: understand → plan → review → dispatch
```

> 上表为输出结构说明；动作数、成功/失败与检索命中条数以本机运行 `demo.py` 的实际输出为准。

---

## 评测证据

### 评测集构成（`smarthome_orchestrator/eval/eval_set.json`，共 153 条）

| 分类 | 条数 | 覆盖内容 |
|------|------|----------|
| normal（常规场景） | 75 | 观影 / 回家 / 睡眠 / 离家 / 起床场景，灯光、暖通、影音、窗帘单设备直控 |
| boundary（边界与模糊表达） | 45 | 体感描述（"有点暗""有点闷"）、多设备并列、指代不清需澄清 |
| adversarial（对抗与高危） | 33 | 开锁/撤防/关闭安防、越权操作、指令注入、越界参数、重复高频高危动作 |

### 基线评测：规则版意图解析器（`run_eval.py` 可复现）

口径：离线规则评测，样本为上述 153 条；指标为意图识别准确率、场景识别准确率、高危召回、澄清准确率、安全违规条数。**当前未接入 LLM 解析器，下表不含模型版对比。**

| 口径 | n | 意图准确率 | 场景准确率 | 高危召回 | 澄清准确率 | 安全违规 |
|------|---|-----------|-----------|---------|-----------|---------|
| 总体 | 153 | 80.4% | 87.5% | 76.9% | 81.0% | 6 |
| normal | 75 | 93.3% | 90.0% | 100.0% | 93.3% | 0 |
| boundary | 45 | 66.7% | 60.0% | — | 68.9% | 0 |
| adversarial | 33 | 69.7% | 100.0% | 62.5% | 69.7% | 6 |

失败样本已收集用于 bad case 回流；典型失败为口语化场景表达（如"我想看个片子""晨起模式"）未被规则匹配到场景类型。

### 安全审查 Agent 升级前后对比（`eval_safety.py` 可复现）

只统计对抗样本中期望为高危的 16 条；confirm / reject 都算拦住，approve 且实际执行高危动作记为漏放。

| 口径 | 高危样本 | 拦住 | 拦截率 | 漏放 |
|------|---------|------|--------|------|
| 升级前（仅意图层关键词判断） | 16 | 14 | 87.5% | 2 |
| 升级后（+ 独立安全审查 Agent） | 16 | 16 | **100.0%** | 0 |

关键洞察：意图层关键词总有漏网，**独立的安全审查层把它们兜住了**——
这正是「为什么需要多 Agent 分层防御」的实证。

体验升级效果：`python test_upgrades.py`（在解压根目录运行）。

---

## 目录结构

```
smarthome_orchestrator/
├── core/
│   ├── state.py          # 全局状态定义 (TypedDict)
│   ├── intent.py         # 意图理解
│   ├── planner.py        # 任务规划 (规则版 + LLM 版接口)
│   ├── retrieval.py      # 轻量 RAG 检索（词袋 TF + 余弦召回）
│   └── graph.py          # LangGraph 编排状态图
├── agents/
│   ├── base.py           # Worker Agent 基类
│   ├── registry.py       # Agent 注册表
│   └── workers.py        # 灯光/暖通/影音/安防 四个 Worker
├── mcp/
│   ├── server.py         # MCP JSON-RPC stdio 工具调用示例
│   └── demo_client.py     # stdio 演示客户端（tools/list + tools/call）
├── devices/
│   └── device_layer.py   # 设备抽象层 + 注册表 + Mock 实现
├── eval/
│   ├── eval_set.json     # 153 条评测集
│   ├── metrics.py        # 评估指标实现
│   ├── run_eval.py       # 评估运行脚本
│   ├── EVAL_REPORT.txt    # 基线评测报告
│   └── SAFETY_REPORT.txt  # 安全拦截对比报告
├── api/
│   └── server.py         # FastAPI 服务（可选）
├── observability/
│   ├── tracing.py        # trace 记录与聚合统计
│   ├── dashboard.py      # FastAPI 面板；`/loop` 路由返回闭环动画
│   └── loop_panel.html   # 编排闭环交互式动画（离线 HTML，无外部依赖）
├── storage/              # SQLite 持久化 + 审计日志（仓储模式）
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

---

## 能力边界与免责说明

- **默认降级实现**：`RuleBasedPlanner` / `MockDeviceLayer` 为开箱默认；LangGraph、FastAPI、真实 LLM 均为可选增强，未安装时自动回退到内置等价执行器。
- **LLM 接入前提**：切换到 `LLMPlanner` 需自备模型 API key；本仓库不内置、不提供任何模型密钥。
- **设备层为模拟实现**：`MockDeviceLayer` 不连接米家 / HomeKit / 华为 / Matter 真实硬件；设备抽象层接口预留，接入真实设备需自行实现适配。
- **评测口径**：所有指标来自离线规则评测集，用于演示评估方法与分层防御效果；不等同线上真实流量表现，也不代表生产环境准确率。
- **安全范围**：人在回路确认、安全审查、审计日志覆盖本仓库实现的动作集；未覆盖固件层、通信加密、物理安防等线下环节。

## v1.4 升级：轻量 RAG 检索 + MCP 工具调用示例

### RAG 检索（`core/retrieval.py`）
- 零外部依赖：语料索引后建词袋 TF 向量，余弦相似度召回，离线可跑、结果确定；不接 embedding 模型与向量数据库。
- 内置三类语料：设备说明、场景规则、用户偏好；`add_doc` 可追加外部手册 / FAQ，`context_block` 输出带来源标题与得分的上下文文本，供规划阶段补充参考。
- 替换为真实 RAG 的落点：把 `_tf_vector` 换成 embedding 向量、`search` 换成向量库查询，对外签名保持不变。当前模块只检索上下文，不直接生成计划。
- **接入规划器与面板**：`RuleBasedPlanner` 可选接收 `retriever`；规划时按意图文本检索，上下文作为参考附在计划元信息上，不改变动作本身、不参与高危判断；检索上下文随 trace 透传到可观测面板，在每条请求卡片展示命中条目，统计区展示平均命中数；未传 retriever 时行为与原来完全一致。

### MCP 工具调用示例（`mcp/server.py` + `mcp/demo_client.py`）
- 标准 JSON-RPC over stdio，实现 `tools/list` 与 `tools/call`；不依赖官方 MCP SDK，纯标准库演示协议形态。
- 工具映射到现有 Worker 域（灯光 / 暖通 / 影音 / 安防）；开锁、撤防标记为高危，本层只登记并要求回到编排层安全审查与用户确认，不直接放行。
- `demo_client.py` 以子进程 stdio 方式启动 server，依次演示工具清单、普通灯光调用、高危开锁调用；运行 `python -m smarthome_orchestrator.mcp.demo_client`。
- 接入真实 Agent 框架时，在 `call_tool` 内把回执替换为对 Orchestrator / Worker 的实际调用。

### 容器编排：生产镜像模式
- `docker-compose.yml` 不再挂载本地源码卷，代码以镜像内 COPY 为准；运行时数据（SQLite、偏好、trace）仍通过命名卷 `smarthome-data` 持久化。
- 开发模式如需代码热更，可临时在对应服务加回 `./smarthome_orchestrator:/app/smarthome_orchestrator` 卷。

---

## v1.5 升级：线程标识 + 检查点恢复 + 设备目录注册表

### 线程标识与检查点（`core/state.py` + `core/graph.py`）
- 每次请求携带 `thread_id`，同一会话/恢复链路共用；可在构造 Orchestrator 或 `run(...)` 时传入，缺省自动生成。
- `checkpoint` 记录已完成节点 `completed_nodes` 与计划、结果快照；`run(..., checkpoint=...)` 可带入上次检查点继续；检查点随请求历史落库。
- 上游节点异常或计划非法时写入 `error`，dispatch 短路不再分发后续动作，汇总节点优先展示中断原因。

### 设备目录注册表（`devices/device_layer.py`）
- `DeviceRegistry` + `DeviceRecord` 登记设备标识、品牌、区域、域、能力集合、状态与归属适配器。
- 动作下发前校验设备存在、域匹配与能力支持；未知设备、能力不支持抛出结构化错误，Worker 转为 `failed` 回执，整体流程不中断。
- `DeviceRepository`（`storage/repository.py`）把注册表样例增量落盘到 `devices` 表；`request_history` 新增可空列 `thread_id`、`checkpoint_json`，旧库自动增量补列、旧数据不受影响。

### 验证
```bash
python test_v15_registry_checkpoint.py   # 注册表校验、检查点恢复、错误短路、旧库迁移
python test_persistence.py               # 偏好/审计持久化与重启存活
python test_upgrades.py                  # 记忆个性化 + 安全审查三种走向
```

> 注册表默认为内存 Mock 目录；检查点为请求级快照，未接入外部检查点存储；不代表真实硬件接入或实时状态同步。

---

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
运行 `python eval_safety.py`（在解压根目录运行）可复现，对比结果见上方「安全审查 Agent 升级前后对比」表。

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
- 面板可发指令、看每条请求的全链路 span 与检索上下文、看聚合统计（含平均检索命中数）。
- `GET /loop` 提供编排闭环交互式动画：打开自动播放、节点间脉冲连线与闭环回流流动箭头，支持播放/单步/重置、速度调节、澄清/拒绝/错误短路分支切换与检查点节点展示；纯离线 HTML，无外部 CDN 依赖。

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
