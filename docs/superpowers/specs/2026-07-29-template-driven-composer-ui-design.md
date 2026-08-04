# 模板驱动歌词任务创建 UI 设计

日期：2026-07-29
状态：待用户审阅
范围：歌曲生产对话泳道 Lite 的新建任务区域（P0）

## 1. 目标

把现有“旧 Case 表单”改为“模板驱动的模板 Case 创建入口”。生产人员应能在
不理解底层 Runtime 合同的前提下，选择一个已经真实验收的歌词风格模板，填写该
模板定义的输入字段，锁定三 Agent 的模型配置，并创建一个可进入现有三泳道的
模板生产 Case。

本阶段不重新设计三泳道。现有“固定总控 / 生成 / 审核三列、每次真实 Agent
调用一张卡片、箭头表示实际路由”的主结构继续保留。

## 2. 已确认的产品决策

- 工作台只处理单首歌词的创建、运行、返修、审核和交付。
- 风格模板决定不可覆盖的核心风格、结构和审核标准。
- 只有对标歌词必填；金句、意象、规避词、韵脚均为选填。
- 模板 `active` 才能创建生产 Case；`draft` 可以展示，但不可选择或提交。
- 模型、Thinking 和模板版本在创建时冻结到 Case，运行中不可修改。
- 现有三泳道、Agent 卡片、输入/输出、thinking 折叠和路由箭头保留。
- 本阶段不做模板编辑器、批量生产、跨任务数据报表或 Runtime 重构。

## 3. 现状与问题

当前后端已经具备模板运行时：

- `GET /api/templates`：公开 active 模板目录。
- `GET /api/templates?include_development=true`：供本机创建页使用的安全模板目录，
  除 active 模板外还返回 draft 的摘要。
- `GET /api/templates/{template_id}/versions/{version}`：版本输入 Schema 和推荐模型。
- `POST /api/template-cases`：创建生产模板 Case。

但现有前端仍使用旧表单，并提交到 `POST /api/cases`。旧字段包括“风格要求、
补充要求、禁用词”，与模板版本的 `input_schema` 并非同一合同。因此，当前 UI
不能真正选择模板、不能按模板生成输入字段，也不能创建模板 Case。

## 4. P0 页面行为

### 4.1 新建任务入口

保留现有可折叠的“新建歌词生产任务”面板，但内部替换为两步：

1. 选择模板与版本。
2. 填写该版本定义的生产物料并锁定模型配置。

用户展开面板时，页面加载模板目录。加载中显示骨架或“正在读取可用模板”；失败时
显示可重试错误，不允许提交。

### 4.2 模板与版本选择

每个模板卡片展示：

- 显示名称和描述；
- 当前状态：`active` 或 `draft`；
- 默认版本；
- 模板固定的核心结构摘要；
- 该版本是否可生产。

交互规则：

- `active` 模板可选中，默认选择其 `default_version`。
- `draft` 模板显示为禁用态，文案为“尚未完成真实 Pi 验收，不可生产”。
- 当模板有多个 active 版本时，选中模板后展示版本下拉框；版本切换立即重新加载
  对应 Schema 和推荐模型。
- 若系统没有 active 模板，表单显示阻断原因，开始按钮禁用。

为了保持已发布 API 的默认隐私边界，创建页使用
`GET /api/templates?include_development=true`。draft 仅返回模板 ID、显示名称、描述、
状态、开发版本和禁用原因；不得返回 draft 的输入 Schema、推荐模型、Skill、Prompt、
Validator、attestation 或任何运行包路径。只有 active 模板可继续请求版本详情。

### 4.3 Schema 驱动的字段渲染

前端以版本 API 返回的 JSON Schema 作为字段唯一来源，不在 UI 中硬编码山歌字段。
字段的 `title` 作为标签，`required` 决定必填标记，`maxLength`、`maxItems` 和
`additionalProperties: false` 由前端辅助校验、后端最终校验。

当前山歌模板的视觉映射：

| Schema 字段 | 页面组件 | 必填 | 提交值 |
|---|---|---:|---|
| `reference_lyrics` | 多行文本框 | 是 | string |
| `golden_line` | 单行文本框 | 否 | string，空值不提交 |
| `imagery` | 标签输入 | 否 | string[]，去除空项和重复项 |
| `avoid_terms` | 标签输入 | 否 | string[]，去除空项和重复项 |
| `rhyme` | 单行文本框 | 否 | string，空值不提交 |

标签输入允许中文逗号、英文逗号或 Enter 分隔；失焦时完成最后一个标签。页面只把
非空值放入 `inputs`，不伪造模板未声明的字段。

### 4.4 模型配置

保留当前总控、生成、审核 Agent 的 Provider、Model、Thinking 三组选择器。

- 初始默认值来自模板版本 API 的 `recommended_models`。
- 用户可以在创建前逐 Agent 调整为 Pi 目录中实际可用的模型。
- 若模型目录未加载、选择组合无效或 Provider 不可用，开始按钮禁用并给出原因。
- 创建成功后的 Case 只展示快照；不支持在运行中修改。

### 4.5 Case 提交

前端创建模板 Case 时只调用 `POST /api/template-cases`：

```json
{
  "template_id": "mountain-song",
  "template_version": "v1",
  "inputs": {
    "reference_lyrics": "...",
    "golden_line": "...",
    "imagery": ["..."],
    "avoid_terms": ["..."],
    "rhyme": "ang"
  },
  "max_repairs": 3,
  "agent_config": {
    "supervisor": {"model": "provider/model", "thinking": "medium"},
    "generator": {"model": "provider/model", "thinking": "high"},
    "reviewer": {"model": "provider/model", "thinking": "high"}
  }
}
```

成功后关闭创建面板、刷新任务列表并直接打开返回的 `case_id`。失败时保留用户输入，
在表单顶部展示服务端错误；不得降级成旧 Case 创建请求。

## 5. UI 层级与文案

创建区的推荐顺序：

```text
新建歌词生产任务
  01 选择风格模板和版本
  02 填写生产物料
  03 确认 Agent 模型配置
  [开始真实生产]
```

在字段说明中明确“模板决定核心风格和审核标准”。不向用户展示完整 Skill、系统
Prompt 或 Runtime 合同；这些属于创建后的生产证据，保持在泳道卡片内默认折叠。

## 6. 错误处理与边界

- 模板目录读取失败：显示“无法读取可用模板”，提供重试；禁止创建。
- 模板版本读取失败：清空动态字段，禁止创建，不能使用旧版本残留字段。
- 必填字段为空：字段级错误，提交不发请求。
- 数组字段超过 Schema 限制：字段级错误，提交不发请求。
- 服务端 Schema 或 active 验证失败：保留输入并显示返回原因。
- 不向旧 `/api/cases` 回退；旧 Case 浏览和历史数据仍可在任务列表中查看。

## 7. 实现边界

预期改动仅限：

- `app/server.py`、`app/template_registry.py`：新增安全的开发模板目录查询；不改变
  默认 active-only 目录和模板生产权限。
- `static/index.html`：替换创建区结构。
- `static/app.js`：加载模板、动态表单、标签输入、模板 Case 提交。
- `static/model-config.js`：复用现有模型目录和 Thinking 选择逻辑，支持模板推荐默认值。
- `static/styles.css`：模板卡、动态字段、错误态和窄屏布局。
- 对应前端与 API 契约测试。

不修改 `app/orchestrator.py`、Supervisor Runtime、Pi 调用、模板目录结构或现有
Case Journal 格式。

## 8. 验收标准

1. 默认 `GET /api/templates` 继续只返回 active 模板；创建页专用开发目录可列出
   active 和 draft 摘要，且 draft 无法创建。
2. 选中山歌 `v1` 后只显示五个 Schema 字段，且只有对标歌词标为必填。
3. 金句、意象、规避词、韵脚为空时可以创建；对标歌词为空时不能创建。
4. 标签字段被规范化为非空、不重复的数组。
5. 模型默认值来自模板版本，且可在创建前独立调整。
6. 提交只发送 `POST /api/template-cases`，请求体不包含旧字段。
7. 创建成功后打开模板 Case，任务标题、模板版本、模型配置与 Case 返回快照一致。
8. 开发目录中的 draft 不泄露输入 Schema、推荐模型、Skill、Prompt 或运行包路径。
9. 模板或模型目录加载失败时，用户可见错误、可重试且不能误创建。
10. 现有三泳道和旧 Case 浏览不回归。

## 9. 后续阶段（不在 P0 实现）

- P1：在现有泳道中显示代码硬门、模板门禁、RepairTicket、冻结行和版本级质量证据。
- P2：任务筛选、失败恢复、导出歌词 / Case 轨迹 / 验收报告。
- P3：模板编辑器、批量生产、跨任务质量分析。
