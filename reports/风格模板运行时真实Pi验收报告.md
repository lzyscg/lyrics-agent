# 风格模板运行时真实 Pi 验收报告

验收日期：2026-07-27

分支：`codex/pi-swimlane-lite`

直接实施合同：`STYLE_TEMPLATE_RUNTIME_SPEC.md`

## 结论

`mountain-song/v1` 已通过模板运行时的真实 Pi 正常案例：生成 v1 被公共硬门打回，
同一生成 Session 完成定点返修，v2 通过公共硬门和模板门禁，并由新的审核 Session
冷审；总控给出 `DELIVER` 后，evaluation Case 只进入 `evaluation_complete`，
没有产生生产交付副作用。

`young-contemporary/v1` 目录、输入合同、生成 Skill、审核 Skill 和 Prompt 已完成，
但按产品决定保持 draft；未用模拟输出或旧山歌结果冒充其真实验收。

## 页面截图

![mountain-song v1 真实 Pi 模板验收泳道](../output/playwright/template-mountain-ph009-evaluation.png)

截图对应 `case-20260727-161359-c4ee0f`，直接展示：

- 第一层生产任务与第二层歌词版本；
- 固定总控、生成、审核三个泳道；
- 五个实际 Agent 轮次和消息流向；
- 默认折叠的实际模型输入与 thinking；
- v1、v2 完整歌词、行级差异和最终歌词；
- `mountain-song/v1`、实际模型与 evaluation 终态。

## 模板与运行合同

```text
case_kind: template_evaluation
creation_schema_version: template-case-v1
template_id: mountain-song
template_version: v1
template_digest: 9092cc67dfc88ec60400383dade113f89e3664485d363550dcaffb9fa8d5a14f
platform_runtime_contract_digest: eb036c070e7651ee79e7f544fe37e05fbc5029568efbe23f22a09386c526f7c0
actual provider/model: opencode/deepseek-v4-flash
Pi version: 0.81.1
```

Case 创建时已把版本目录复制到私有 `runtime_bundle`。生成与审核加载的是该 Case
内的 Skill 和 Prompt，不读取全局模板目录；每次 Agent、公共硬门、模板门禁及
最终状态变更前都会重新计算摘要。

## 正常真实 PH-009 案例

### 实际业务输入

```json
{
  "reference_lyrics": "山风吹过青石坡\n阿妹河边洗衣裳\n隔岸歌声随水响\n月光照在山梁上",
  "golden_line": "我的那个心上人",
  "imagery": ["青石坡", "河水", "月光"],
  "avoid_terms": ["永远", "注定"],
  "rhyme": "ang"
}
```

### Agent 关键输入和输出

总控初始代码 envelope：

```text
phase: initial
content_version: 0
allowed_actions: SEND_GENERATOR, ASK_HUMAN
```

总控真实输出：

```text
SEND_GENERATOR
```

生成 Agent 初始输入包含完整参考歌词、金句、意象、规避词、韵脚和
`previous_lyric: null`。其真实输出即下方 v1。

v1 公共硬门：

```text
golden_line_occurrence_positions: [4, 16]
golden_line_only_at_9_and_13: false
pass: false
```

第二轮生成的实际 RepairTicket：

```text
代码硬门拒绝歌词 v1
仅允许修改第 4,9,13,16 行
其他行逐字冻结
```

返修后的代码证据：

```text
allowed_lines: [4, 9, 13, 16]
locked_lines: [1, 2, 3, 5, 6, 7, 8, 10, 11, 12, 14, 15]
changed_lines: [4, 9, 13, 16]
locked_lines_unchanged: true
changed_only_allowed: true
public_gate_pass: true
template_gate_pass: true
```

审核 Agent 只收到 v2、v2 硬门结果和模板冷审要求。真实输出：

```text
结论：通过

整首歌词自然流畅，构建了阿妹河边洗衣、阿哥对岸唱歌的具体生活场景，
人物明确，动作具体，道具和时空来源清晰。第9行和第13行的
“我的那个心上人”作为直接呼告，符合山歌核心要求。
```

中间件归一化结果：

```text
decision: APPROVE
affected_lines: []
scope: NONE
```

总控最终真实输出：

```text
DELIVER
```

代码联合谓词成立后，evaluation Case 进入 `evaluation_complete`，路由目标是
`evaluation_result`，没有路由到生产 `delivery`。

### 返修前完整歌词 v1

```text
山风吹过青石坡
阿妹河边洗衣裳
水声哗哗伴歌响
我的那个心上人

阿哥对岸把歌唱
歌声飘过水中央
阿妹低头轻轻笑
手搓衣裳心里慌

月光照亮青石坡
河水倒映两个人
阿妹抬头应一声
阿哥踏水过河梁

双手拉住阿妹手
山风轻轻吹衣裳
月亮躲进云里头
我的那个心上人
```

### 返修后完整歌词 v2

```text
山风吹过青石坡
阿妹河边洗衣裳
水声哗哗伴歌响
歌声悠悠飘过江

阿哥对岸把歌唱
歌声飘过水中央
阿妹低头轻轻笑
手搓衣裳心里慌

我的那个心上人
河水倒映两个人
阿妹抬头应一声
阿哥踏水过河梁

我的那个心上人
山风轻轻吹衣裳
月亮躲进云里头
阿妹心里暖洋洋
```

### 最终完整歌词

```text
山风吹过青石坡
阿妹河边洗衣裳
水声哗哗伴歌响
歌声悠悠飘过江

阿哥对岸把歌唱
歌声飘过水中央
阿妹低头轻轻笑
手搓衣裳心里慌

我的那个心上人
河水倒映两个人
阿妹抬头应一声
阿哥踏水过河梁

我的那个心上人
山风轻轻吹衣裳
月亮躲进云里头
阿妹心里暖洋洋
```

### Session 变化

```text
supervisor:
  case-20260727-161359-c4ee0f__supervisor

generator v1/v2:
  case-20260727-161359-c4ee0f__generator

reviewer v2:
  case-20260727-161359-c4ee0f__reviewer__v2__2c65
```

总控与生成 Session 保持；审核只在 v2 通过两层代码门禁后创建，是该版本的新冷审
Session。

## 真实失败驱动的中间件修复

第一次模板 Case `case-20260727-161002-0e894f` 的审核模型返回 Markdown 表格，
明确判定返修并指出第 15、16 行，但旧适配器不能从表格首列提取行号，Case 按
`semantic_output_invalid` fail-closed，没有错误流转。

已把该真实输出固化为自动化回归，适配器现在能归一化为：

```text
decision: REPAIR
affected_lines: [15, 16]
scope: STRUCTURAL
```

随后重新运行新的真实 Case，完成上述完整闭环。这个修复位于中间件，不要求审核
模型额外记忆 JSON 或字段格式。

## NEG-PH009-L4 定点返修

原有真实证据保存在 `reports/NEG-PH009-L4_real.json`。该案例中：

- 第一轮真实冷审没有识别第 4 行问题，这是模型质量失败；
- 确定性 fixture 只用于验证路由机制，不冒充真实审核；
- 真实生成 Agent 完成第 4 行定点返修；
- 其余 15 行逐字冻结；
- v2 使用新的审核 Session 冷审。

返修前完整歌词：

```text
山风吹过青石坡
阿妹河边洗衣裳
木槌声声催日落
心里头想那个我的郎

歌声越过清清水
妹把衣裳放石旁
抬头应他山中调
两岸回声绕山梁

我的那个心上人
你在对岸等月光
我把心声唱给你
木叶轻轻落水上

我的那个心上人
今夜歌声作桥梁
明朝同走青石路
山花开满旧村庄
```

返修后与最终完整歌词：

```text
山风吹过青石坡
阿妹河边洗衣裳
木槌声声催日落
心里头想我的那个郎

歌声越过清清水
妹把衣裳放石旁
抬头应他山中调
两岸回声绕山梁

我的那个心上人
你在对岸等月光
我把心声唱给你
木叶轻轻落水上

我的那个心上人
今夜歌声作桥梁
明朝同走青石路
山花开满旧村庄
```

```text
changed_lines: [4]
locked_lines_unchanged: true
review_v1_session: NEG-PH009-L4__reviewer__v1
review_v2_session: NEG-PH009-L4__reviewer__v2
```

## 自动化机制覆盖

本轮全量测试覆盖：

- 受限 Schema 和五字段两次校验；
- optional 金句；
- 规避词 4 次通过、5 次失败与最小问题行；
- active attestation 摘要绑定；
- symlink、hardlink、摘要碰撞与原子发布；
- ready 临时目录恢复和 orphan 隔离；
- Validator Worker timeout、崩溃、输出上限、空 checks 和最小环境；
- Case 私有 Skill/Prompt、重启恢复和 snapshot quarantine；
- 公共硬门 → 模板门禁 → 冷审 → 总控；
- 模板门禁直接返修、生成 Session 持久和冻结行；
- draft evaluation 与 production delivery 隔离；
- 全量 Case 索引和损坏 Case 可见；
- Markdown 审核表格的真实中间件回归；
- legacy API、页面与模型选择回归。

## 未解决问题

1. 本机 Pi 0.81.1 当前只枚举并配置了 `opencode` 与 `opencode-go` provider，
   没有独立 `deepseek` provider/auth；因此本次真实验收实际使用
   `opencode/deepseek-v4-flash`。没有伪造为 DeepSeek 官方 API 验收。
2. `young-contemporary/v1` 缺少用户真实生产输入，保持 draft，不能由普通 API
   创建 production Case。
3. 正常案例的“阿哥踏水过河梁”存在物理合理性风险，而真实审核给出了通过。
   这是内容审核模型质量风险，不是机制通过就自动消失的问题。
4. 本阶段按锁定范围完成后端模板运行时；现有新建任务表单仍是 legacy 表单，
   模板选择与五字段新前端应在后续页面重构阶段实现。
