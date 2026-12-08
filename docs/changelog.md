# 变更记录（Changelog）

本文件记录产品版本、功能模块、数据结构变更与已知边界。版本号遵循语义化版本（SemVer）：

- **MAJOR**：不兼容的接口或数据结构变更。
- **MINOR**：向后兼容的新功能。
- **PATCH**：向后兼容的修复、样本补充、文档勘误。

## 版本同步规则

| 检查项 | 位置 | 规则 |
|---|---|---|
| 产品版本 | `smarthome_orchestrator/__init__.py` 的 `__version__` | 随 MAJOR / MINOR / PATCH 同步递增 |
| 评测集版本 | `smarthome_orchestrator/eval/eval_set.json` 的 `meta.version` | 与产品次版本对齐；新增样本不覆盖旧样本 |
| 数据库结构版本 | `smarthome_orchestrator/storage/database.py` 的 `SCHEMA_VERSION` | 表结构变更才递增；只加可空列视为兼容变更，独立于产品版本 |
| 数据变更 | 本文件对应条目 | 写明新建表、新增列、字段含义与兼容性边界 |

数据库迁移只做增量建表或加列，不删除旧列或旧数据；`schema_meta` 表记录已应用的结构版本。

---

## 已发布版本（main 分支现有实现）

### v1.5.2 — 闭环动画连线与自动播放（PATCH，前端演示）

**日期口径**：对应 main 分支已落地代码；未单独打 Git Tag。结构版本 `SCHEMA_VERSION = "2"` 不变。

**新增功能**
- `observability/loop_panel.html`：页面加载后自动播放；节点之间增加依次点亮的脉冲连线箭头，汇总回流节点到理解节点的闭环箭头带流动光效；正常链路结束后自动重播。
- 连线状态与当前节点、已完成节点同步；澄清、拒绝、错误短路分支不进入闭环回流动画。

**涉及模块**

| 模块 | 改动 |
|---|---|
| `observability/loop_panel.html` | 两行节点布局、连线箭头元素、边状态高亮、回流流动线条、自动播放与重播 |
| `__init__.py`、`api/server.py` | 产品版本号对齐 `1.5.2` |

**数据更新**：无数据库表或列变更；`SCHEMA_VERSION` 保持 `2`；评测集 153 条样本不变，`meta.version` 保持 `1.4`。

**已知边界**
- 连线为前端状态演示，不读取真实 trace；边状态由本地节点进度驱动。
- 自动重播仅用于演示节奏，不代表事件驱动的常驻 Agent 循环。

### v1.5.1 — 编排闭环交互式动画（PATCH，前端演示）

**日期口径**：对应 main 分支已落地代码；未单独打 Git Tag。结构版本 `SCHEMA_VERSION = "2"` 不变。

**新增功能**
- `observability/loop_panel.html`：纯 HTML/CSS/原生 JS 的闭环动画，节点与 `core/graph.py` 一致（understand / plan / review / confirm / dispatch / summarize）；支持播放/暂停、单步、重置、速度调节、分支切换（正常闭环 / 缺参澄清 / 高危拒绝 / 错误短路）、节点说明查看与检查点已完成节点展示。
- `observability/dashboard.py`：新增 `GET /loop` 路由返回动画页面；主面板增加入口链接。

**涉及模块**

| 模块 | 改动 |
|---|---|
| `observability/loop_panel.html` | 新建；离线可打开，无外部 CDN 依赖 |
| `observability/dashboard.py` | 读取面板 HTML 的 `/loop` 路由；主面板入口链接 |
| `__init__.py`、`api/server.py` | 产品版本号对齐 `1.5.1` |

**数据更新**：无数据库表或列变更；`SCHEMA_VERSION` 保持 `2`；评测集 153 条样本不变。

**已知边界**
- 动画为结构演示，未绑定实时 trace；节点状态不读取真实 span。
- 不代表事件驱动的常驻 Agent 循环；定时/传感器触发属 v1.6.0 计划范围。

### v1.5.0 — 状态可靠性：线程标识 + 检查点恢复 + 设备目录注册表

**日期口径**：对应 main 分支已落地代码；未单独打 Git Tag。结构版本 `SCHEMA_VERSION = "2"`。

**新增功能**
- `thread_id`：每次请求携带线程标识，同一会话/同一恢复链路共用；可在 `Orchestrator` 初始化或 `run(...)` 传入，缺省时自动生成。
- 节点边界检查点 `checkpoint`：记录已完成节点 `completed_nodes` 与计划、结果快照；`run(..., checkpoint=...)` 可带入上次检查点恢复；检查点随请求历史落库。
- 设备注册表 `DeviceRegistry` + `DeviceRecord`：登记 `device_id / brand / room / category / capabilities / state / adapter`；动作下发前校验设备存在、域匹配与能力支持；未知设备、能力不支持返回结构化错误，由 Worker 转为 `failed` 回执，不中断整体流程。
- 错误短路路由：上游节点异常或计划非法时写入 `error`，dispatch 不再分发后续动作，汇总节点优先展示中断原因。
- 设备目录仓储 `DeviceRepository`：把注册表样例增量落盘到 `devices` 表；查询接口与内存注册表一致。

**涉及模块**

| 模块 | 改动 |
|---|---|
| `core/state.py` | `HomeState` 增加 `thread_id`、`checkpoint`、`error` 字段；`new_state` 接收 `thread_id` |
| `core/graph.py` | 线程标识透传、检查点记录、恢复入口、上游错误短路与历史持久化字段 |
| `devices/device_layer.py` | `DeviceRecord`、`DeviceRegistry`、存在性/能力校验、`DeviceNotFoundError` / `CapabilityNotSupportedError` |
| `agents/base.py` | 捕获注册表错误并转为 `failed` 回执；离线/未知设备/能力不支持统一降级 |
| `storage/database.py` | 新建 `devices` 表；`request_history` 增加可空列 `thread_id`、`checkpoint_json`；旧库增量补列迁移 |
| `storage/repository.py` | `HistoryRepository.save` 携带线程标识与检查点；新增 `DeviceRepository` |
| `test_v15_registry_checkpoint.py` | 注册表校验、检查点恢复、错误短路、旧库迁移与历史可读测试 |

**数据更新**

| 数据对象 | 变更 |
|---|---|
| `devices` 表（新建） | `device_id / brand / room / category / capabilities(JSON) / state_json / adapter / updated_at`；主键 `(device_id, category)` |
| `request_history` | 新增可空列 `thread_id`、`checkpoint_json`；旧行两列为空，不删除旧列或旧数据 |
| `schema_meta` 表 | 记录结构版本 `2`；迁移只做增量建表/加列 |
| 评测集 | 153 条样本不变（normal 75 / boundary 45 / adversarial 33）；本版本未改动 `meta.version`，保持 `1.4` |

**已知边界**
- 注册表默认为内存 Mock 目录；`devices` 表为可选落盘，未做设备在线状态实时同步。
- 检查点为请求级内存快照，经历史仓储持久化；未接入外部检查点存储或 LangGraph 原生 checkpoint。
- 不代表真实品牌硬件接入、事件总线或多用户权限隔离。

### v1.4.0 — 轻量 RAG 检索 + MCP 工具调用示例

**日期口径**：对应 main 分支已落地代码；未单独打 Git Tag。

**新增功能**
- `core/retrieval.py`：零外部依赖的词袋 TF + 余弦召回；内置设备说明、场景规则、用户偏好三类语料；检索上下文只作规划参考，不生成计划、不参与高危判断。
- `mcp/server.py` + `mcp/demo_client.py`：标准 JSON-RPC over stdio，实现 `tools/list` 与 `tools/call`；开锁、撤防等高危工具在 MCP 层只登记，回到编排层安全审查与用户确认，不直接放行。
- 检索上下文随 trace 透传到可观测面板，展示命中条目与平均命中数；未传入 retriever 时行为与旧版一致。

**涉及模块**

| 模块 | 改动 |
|---|---|
| `core/retrieval.py` | 语料索引、词袋向量、余弦召回、上下文输出 |
| `core/planner.py` | 可选接收 retriever；检索结果附在计划元信息上，不改动作本身 |
| `mcp/server.py` | 工具清单、工具调用入口、高危工具标记 |
| `mcp/demo_client.py` | stdio 子进程演示：工具清单、普通灯光调用、高危开锁调用 |
| `observability/` | 面板展示检索命中条目与统计 |

**数据更新**

| 数据对象 | 变更 |
|---|---|
| 内置检索语料 | 设备说明、场景规则、用户偏好三类文档；当前为内置演示数据，不接外部文档同步 |
| 评测集 | 153 条样本（normal 75 / boundary 45 / adversarial 33）；`meta.version` 对齐 `1.4` |
| 数据库 | 结构无变更；`SCHEMA_VERSION = "1"` |

**已知边界**
- 未接入 Embedding 模型或向量数据库；替换时需保持 `search` 对外签名兼容。
- MCP 示例未使用官方 SDK；真实接入时需把工具回执替换为 Orchestrator / Worker 实际调用。
- 不承诺检索准确率、并发性能或真实品牌硬件兼容性。

### v1.3.0 — 数据持久化 + 审计日志

**新增功能**
- `storage/database.py`：SQLite 关系型存储，仓储模式抽象；三张核心表 `preferences`、`audit_log`、`request_history`。
- `audit_log` 为 append-only 审计记录：用户、时间、输入、动作、裁决、是否执行、拒绝原因。
- `storage/audit_cli.py`：裁决分布与被拒绝高危操作查询；`test_persistence.py` 验证偏好与审计在模拟重启后仍存在。

**涉及模块**

| 模块 | 改动 |
|---|---|
| `storage/database.py` | 连接管理、线程安全、建表与索引 |
| `storage/repository.py` | 仓储模式数据访问抽象 |
| `storage/audit_cli.py` | 审计追溯命令行演示 |

**数据更新**

| 数据对象 | 变更 |
|---|---|
| `preferences` 表 | 用户偏好：`user_id / domain / pref_key / pref_value / updated_at` |
| `audit_log` 表 | 审计日志：`id / user_id / ts / user_input / action / verdict / executed / reason` |
| `request_history` 表 | 请求历史：`trace_id / user_id / ts / user_input / scene / verdict / final_status / total_ms / spans_json` |

**已知边界**
- SQLite 为本地演示存储；切换 PostgreSQL 需改仓储适配层，业务代码不直接写 SQL。
- 审计范围限于本仓库实现的动作集；不覆盖固件层、通信加密与物理安防。

### v1.2.0 — 全链路可观测面板

**新增功能**
- `observability/tracing.py`：每次请求生成一条 trace，记录各节点耗时、状态、输入输出摘要；聚合成功率、节点平均耗时、安全裁决分布。
- `observability/dashboard.py`：自带网页 FastAPI 服务；可发指令、查看 span 链路、检索上下文与聚合统计。
- 离线预览 HTML 内置示例数据，用于作品集截图。

**涉及模块**

| 模块 | 改动 |
|---|---|
| `observability/tracing.py` | trace 记录、节点 span、聚合统计 |
| `observability/dashboard.py` | 面板服务与请求展示 |

**数据更新**：无新增数据库表；trace 经 `request_history` 持久化。

### v1.1.0 — 长期记忆 + 安全审查 Agent

**新增功能**
- `core/memory.py`：本地结构化偏好存储；仅在用户显式表达偏好时学习，规划阶段用偏好覆盖模板默认值。
- `agents/safety_reviewer.py`：独立安全审查节点；编排流程升级为 `understand → plan → review → [confirm/reject] → dispatch`；输出 `approve / confirm / reject`。
- 审查覆盖动作维度、意图维度、频率维度；`eval_safety.py` 对比升级前后高危样本拦截结果。

**涉及模块**

| 模块 | 改动 |
|---|---|
| `core/memory.py` | 偏好读取、写入与规划覆盖 |
| `agents/safety_reviewer.py` | 三维安全判断与裁决输出 |
| `core/graph.py` | 接入审查节点与裁决路由 |
| `eval_safety.py` | 高危样本拦截对比 |

**数据更新**：偏好由 `preferences` 表持久化；无新增表。

---

## 计划版本（尚未实现，以代码、测试与运行结果为准）

### v1.6.0 — 事件规则自动化与 Adapter 接口细化（MINOR，P1）

**计划功能**
- 规则模块 `Trigger / Condition / Action / Fallback`；触发源覆盖定时、传感器状态、设备事件、手动指令；动作复用现有 `Task`、Worker、安全审查与 `TaskResult`。
- Adapter 基类细化注册、状态读取、命令执行、错误映射；品牌私有参数封闭在 Adapter 内部；密钥经环境变量注入，不入库。
- 规则启停、版本记录与执行审计。

**计划涉及模块**

| 模块 | 改动 |
|---|---|
| `core/rules.py`（新建） | 规则结构、条件求值、动作序列生成 |
| `agents/workers.py` | 规则动作经同一 Worker 通道执行，回执结构不变 |
| `devices/device_layer.py` | Adapter 状态读取与错误映射；Mock 规则演示样例 |
| `storage/database.py` | 新建 `automation_rules` 表；审计日志关联规则 ID |
| `observability/tracing.py` | 规则触发来源与条件命中结果进入 trace |

**计划数据更新**

| 数据对象 | 变更 |
|---|---|
| `automation_rules` 表（新建） | `rule_id PK / name / trigger JSON / condition JSON / actions JSON / fallback JSON / enabled / version / created_at / updated_at` |
| `audit_log` | 计划增加可空列 `rule_id`，区分指令触发与规则触发 |
| `devices` 表 | 计划增加 `last_seen`、`state_source`（mock / adapter_receipt / external_event） |
| 评测集 | `meta.version` → `1.6`；规则误报、依赖顺序、前置失败、条件不满足样本 |

### v1.7.0 — MCP 参数校验与检索元数据过滤（MINOR，P2）

**计划功能**
- 工具参数 Schema 收紧：必填字段、枚举闭集、数值范围、禁止额外字段；结构校验后做语义校验（亮度区间、温度区间、设备归属、动作与能力匹配）。
- 检索元数据过滤：按 category、room、device_type、scene 过滤召回；保留词袋 TF 基线，关键词兜底优先于向量库替换。
- 工具清单与 Planner 标准动作、设备能力目录保持同步。

**计划涉及模块**

| 模块 | 改动 |
|---|---|
| `mcp/server.py` | 工具 inputSchema 约束；参数校验失败返回结构化错误，不进入 Worker |
| `core/retrieval.py` | 元数据过滤参数与结果标签；对外签名保持兼容 |
| `devices/device_layer.py` | 能力目录与 MCP 工具清单一致性校验 |
| `eval/` | 非法参数、越界值、无关上下文误召回样本 |

**计划数据更新**

| 数据对象 | 变更 |
|---|---|
| 检索语料 | 文档结构增加 metadata 字段（category / room / device_type / scene） |
| `schema_meta` | 无表结构破坏性变更时仅记录说明；`SCHEMA_VERSION` 不强制递增 |
| 评测集 | `meta.version` → `1.7`；参数校验与检索相关性样本 |

### v1.8.0 — 分层评测体系与 Badcase 回流（MINOR，P2）

**计划功能**
- 评测分层：工具 / Worker 选择、动作依赖顺序、高危拦截、失败降级；检索相关性与澄清质量单列判定。
- 历史失败样本回归化；每次改动跑全量回归。
- 区分运行时 Guardrail 与异步 Evaluator；客观结果代码判定，主观质量预留 LLM-as-judge 接口。

**计划涉及模块**

| 模块 | 改动 |
|---|---|
| `eval/metrics.py` | 分层指标：工具选择、依赖顺序合规、高危拦截、降级成功、检索相关性 |
| `eval/run_eval.py` | 分层报告输出与 badcase 清单导出 |

**计划数据更新**

| 数据对象 | 变更 |
|---|---|
| `eval_set.json` | `meta.version` → `1.8`；`expect` 增加可选 `expected_tools`、`expected_depends_on`；旧样本缺省不报错 |
| 评测报告 | 结果落本地报告文件；不新增线上表 |

### v2.0.0 — 真实品牌 Adapter 接入（MAJOR，前置条件满足后再开）

**触发前提**：v1.5–v1.7 的接口、测试与安全边界稳定；每个 Adapter 有独立测试；密钥经环境变量注入，不进仓库。

**计划功能**：品牌协议 Adapter、本地中枢或协议接入、真实状态同步、鉴权与离线识别。

**计划涉及模块**：`devices/adapters/`（按品牌分文件）、`api/server.py` 鉴权边界、`storage` 设备在线状态表。

**计划数据更新（可能不兼容，故主版本）**：`devices` 表增加协议字段与凭据引用（不存密钥本体）；Adapter 配置结构可能调整；`SCHEMA_VERSION` 升至 2；旧 Mock 数据迁移脚本单独提供。

---

## 禁止写入文档与代码的未验证表述

- 性能相对旧版本的倍数提升、错误率或准确率固定数值承诺。
- 已支持真实品牌硬件、实时状态同步、事件总线、多用户权限隔离。
- 官方 MCP SDK、生产鉴权、云端 Adapter 已接入。
- Matter、Thread、HomeKit、米家开放接口等外部标准协议的兼容性结论。
