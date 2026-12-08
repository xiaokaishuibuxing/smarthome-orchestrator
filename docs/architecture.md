# 跨品牌智能家居联动架构说明

本文只整理当前仓库已经体现的设计边界，以及后续接入真实品牌设备时建议遵循的分层思路。仓库默认设备层仍是 `MockDeviceLayer`，文档中提到的品牌、协议或外部系统均属于适配方向，不代表已经完成真实连接。

## 1. 现有编排主线

```text
用户自然语言
  → understand：意图解析与偏好识别
  → plan：生成带依赖关系的动作计划
  → review：独立安全审查
  → confirm：高危动作二次确认
  → dispatch：按依赖顺序分发到 Worker
  → summarize：汇总成功、失败和澄清结果
```

- Orchestrator 负责状态流转、规划调度、安全门和结果汇总。
- Worker 按设备域处理任务：灯光、暖通、影音、安防、窗帘。
- Device Abstraction Layer 对上接收 `domain / target / action / params`，对下路由到具体 Adapter。
- Retrieval 只提供设备说明、场景规则和用户偏好等上下文，不直接生成计划，也不参与高危判断。

## 2. 统一设备模型建议

后续接入真实品牌前，建议把设备登记为标准结构；当前仓库的 `Task` 和设备层已提供动作、参数、依赖和路由基础，设备目录是后续增量。

```json
{
  "device_id": "living_room_light_01",
  "brand": "example-brand",
  "room": "living_room",
  "category": "light",
  "capabilities": ["on_off", "brightness", "color_temp"],
  "state": {"on": true, "brightness": 40},
  "actions": ["turn_on", "turn_off", "set_brightness"]
}
```

字段约束建议：

| 字段 | 用途 | 边界 |
|---|---|---|
| `device_id` | 系统内稳定标识 | 不依赖封面 URL、品牌临时编号或设备昵称 |
| `brand` | 记录品牌或生态来源 | 品牌差异只暴露给 Adapter |
| `room` | 区域与上下文匹配 | 与 Worker 的 `zone` 参数对应 |
| `category` | 设备能力分类 | 避免把品牌私有字段混入规划逻辑 |
| `capabilities` | 声明可执行能力 | 动作执行前应检查能力是否支持 |
| `state` | 设备最近已知状态 | 真实接入后需通过状态同步或事件更新 |
| `actions` | 标准动作集合 | Adapter 负责翻译成品牌接口命令 |

## 3. Adapter 路由与品牌隔离

现有 `DeviceAbstractionLayer` 使用 Adapter 名称和设备路由表。后续真实实现可以保持同一思路：

1. 设备注册时记录所属品牌、房间、类别、能力和状态来源。
2. Worker 只调用标准动作，不直接拼品牌 API。
3. Adapter 负责鉴权、参数转换、接口调用、错误映射和状态回传。
4. 厂商特有字段留在 Adapter 内部，不进入 Planner 的规则模板。
5. 离线、不可达或能力不支持等错误统一转为 Worker 的 `TaskResult.status = "failed"`，由编排层汇总，不中断其余可执行动作。

## 4. 事件规则与自动化方向

当前演示链路以单次用户指令为输入。跨品牌自动化通常还需要事件触发，建议后续单独设计规则模块：

```text
Trigger：定时、传感器状态、设备事件、手动指令
Condition：房间、模式、时间、设备在线状态、用户偏好
Action：有序或并行的 Worker 动作序列
Fallback：离线、部分失败、重试、通知和审计记录
```

规则中的动作仍应复用 Planner 产出的 `Task` 结构：`task_id`、`domain`、`action`、`params`、`depends_on`。这样事件规则和语音指令可以共享同一套 Worker、安全审查和结果回执。

## 5. 安全边界

- 开锁、撤防等高危动作必须经过编排层审查和用户确认；MCP 工具层不直接放行。
- 安全审查结论保留为 `approve / confirm / reject`，并写入可追溯记录。
- 审计记录应包含用户输入、动作、裁决、是否执行和拒绝原因。
- 当前仓库的安全范围限于已实现动作集；固件安全、通信加密、物理安防等环节不在本仓库覆盖范围内。

## 6. RAG 与 MCP 的后续接口边界

- Retrieval 当前使用词袋 TF 与余弦召回；后续替换为 Embedding 和向量库时，建议保持 `search` 对外签名稳定。
- MCP 示例当前演示 `tools/list` 与 `tools/call`；真实接入时再把工具回执替换为 Orchestrator / Worker 调用。
- 工具描述、输入参数 schema 和高危标记应与 Planner 的标准动作保持一致。

## 7. 待验证项与禁止表述

以下内容在没有对应代码、测试或运行日志前，不能写为已完成：

- 真实品牌设备连接、实时状态同步、事件总线、多用户权限隔离。
- 官方 MCP SDK 接入、生产鉴权、云端 Adapter 部署。
- 并发性能、准确率、拦截率或相对旧版本的倍数提升。
- 外部标准协议（如 Matter、Thread、HomeKit、米家开放接口）的兼容性结论。

新增任何 Adapter、事件规则或检索替换方案后，应补充对应评测样本：缺参澄清、依赖顺序、高危拦截、失败降级、检索相关性。
