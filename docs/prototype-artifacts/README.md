# 智能家居编排控制台 — 原型设计成果

本目录收录 SmartHome Orchestrator 的高保真原型与设计交付物，基于 `smarthome-console-hifi` 原型实际渲染生成，并已通过 22 项验收（详见 `PRD.md`）。

## 目录结构

```
prototype-artifacts/
├── PRD.md                                   # 产品需求文档（含原型交付验收结果）
├── exports/
│   ├── prototype-screens/                   # 六页高保真原型图（2880px 宽 PNG）
│   │   ├── 01-指令台.png
│   │   ├── 02-计划与安全审查.png
│   │   ├── 03-执行结果与降级.png
│   │   ├── 04-意图澄清.png
│   │   ├── 05-可观测与评测.png
│   │   ├── 06-审计与设备.png
│   │   ├── figma-axure-board.png             # 2160×2282 六页总览画板（预览）
│   │   ├── figma-axure-board.svg             # 六页总览画板（可导入 Figma/Axure）
│   │   └── svg/                              # 六张单页 SVG（内嵌对应原图）
│   ├── design-draft/                        # 可编辑设计稿
│   │   ├── smarthome-design-draft.svg       # 2400×2290 设计画板（Token + 组件 + 六页 Frame）
│   │   ├── smarthome-design-draft.png       # 设计稿预览
│   │   └── tokens.json                      # 颜色/字号/圆角/间距/阴影 Token
│   └── axure/                               # Axure 导出产物
│       ├── smarthome-console-hifi.axure.js  # Axure 可执行代码
│       ├── index-bundle.json                # 导出索引包
│       ├── smarthome-console-hifi-html.zip  # HTML 原型归档
│       ├── html-preview/                    # 解压后的 HTML 原型（可直接浏览器打开）
│       └── axure-html-preview.png           # HTML 原型运行验证截图
```

## 交付物口径

- **原型图**：六页 PNG 来自 `smarthome-console-hifi` 原型实际渲染，设计基底为 Stripe。可导入 Figma 或 Axure 作为图像底稿。
- **SVG**：单页 SVG 内嵌对应 PNG，总览画板内嵌压缩 JPEG；文字为矢量，可直接拖入 Figma/Axure。
- **设计稿**：`smarthome-design-draft.svg` 为矢量文本/形状 + 嵌入图像的可编辑底稿，Token 来自原型 `style.css`，可在 Figma 中映射为 Variables。
- **Axure 导出**：由 Make CLI 生成，HTML 包已在 headless Chrome 中验证可正常运行。

## 数据与边界说明

- 设备目录、设备状态与意图识别均为**模拟数据**，用于原型演示。
- 评测数值为**离线评测结论**，非线上真实指标。
- 上述成果为**原型渲染图与可导入底稿**，不是 Figma 原生 `.fig` 或 Axure 原生 `.rp` 文件。生成原生文件需：Figma Dev/Full Seat 并完成 OAuth 授权，或安装 Axure RP 11 + Axhub 插件。
- Figma/Axure 原生写入的当前阻塞与解除条件详见 `PRD.md` 的「原型图输出」与「设计稿 / Axure 导出 / Figma 写入」章节。

## 来源

- 原型工程：`smarthome-prototype/src/prototypes/smarthome-console-hifi`
- 设计 Token：`src/prototypes/smarthome-console-hifi/style.css`
- 设计基底：`design-knowledge/design-md/stripe.md`（snapshot 2026-08-14.2）
