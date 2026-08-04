# 歌词生产台分层 UI 验收报告

## 1. 验收版本

- Git commit：Task 9 验收提交 `4e3922f03dd60dcf1c7456f90db7081e7305e21c`；本轮 review 修复由本文所在后续提交承载。
- Pi version：`0.81.1`
- Provider / model：普通 Case 为 `deepseek/deepseek-v4-flash`；失败对照为 `deepseek/deepseek-v4-pro`；NEG 见第 5 节。
- Template / version：`mountain-song/v1`
- 验收日期：2026-07-29（Asia/Shanghai）
- 验收范围：Task 9 分层 UI、响应式与无障碍补齐、隐私与保护边界审计、真实 Pi 正常 Case、真实 `NEG-PH009-L4` 定点返修。
- 运行地址：`http://127.0.0.1:8791`，仅绑定 loopback；Pi `0.81.1`。
- 结论：UI、响应式、键盘基本路径、隐私与机制测试通过；普通真实 Case 完成一次真实局部返修并交付，真实 NEG 定点返修也通过。另一个官方 DeepSeek Pro Case 因审核输出不满足机器协议而 fail-closed，作为模型协议不稳定性的失败对照保留。

## 2. 自动化机制测试

最终复验命令：

```bash
.venv/bin/python -m py_compile app/*.py
.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.cjs
git diff --check
```

结果：

- Python：编译通过；单元测试 `106/106` 通过。
- Node：前端契约与行为测试 `63/63` 通过。
- 结果：全绿；`git diff --check` 通过。
- 新增覆盖包括：900px Case 卡片断点、窄屏三泳道横向滚动、全屏证据抽屉、路由 live region、错误 alert、语义表头、抽屉焦点圈闭、Escape 焦点恢复，以及忽略段间空行后的 1–16 歌词行级 Diff。
- `git diff --check` 通过。
- 浏览器在 390×844 下实测：Case 页头改为纵向布局，ID、标题、358px 宽操作区和 tabs 均未产生文档级横向溢出；`.lane-scroll` 为 `358px` 可视宽、`960px` 内容宽、`overflow-x:auto`，三列泳道均保留；抽屉为 `390×844`，`role=dialog`、`aria-modal=true`。
- 浏览器实测抽屉初始焦点在关闭按钮；连续 Tab 后仍在抽屉内；Escape 后 URL 移除 `turn` 参数并把焦点还给原“查看本轮证据”按钮。
- 最终浏览器控制台：`0 error / 0 warning`；健康、模型、模板、Case、Journal、Case 列表请求均返回 `200`。

这些测试证明代码拥有的交互与门禁机制，不证明模型内容质量。真实内容证据见第 4、5 节。

## 3. 页面截图

以下截图均由运行在 `8791` 的真实服务生成，没有网络 mock。

- 生产任务中心：`../output/playwright/ui-task-center.png`
- 新建四步任务：`../output/playwright/ui-new-task.png`
- 三 Agent 泳道：`../output/playwright/ui-case-swimlane.png`
- 390px Case 页头与横向泳道：`../output/playwright/ui-case-swimlane-mobile.png`
- 轮次证据抽屉：`../output/playwright/ui-turn-evidence-drawer.png`
- 歌词产物与行级差异：`../output/playwright/ui-lyrics-artifacts.png`
- 模板中心：`../output/playwright/ui-template-center.png`

### 3.1 新建任务

![新建任务四步确认，含真实业务输入和三 Agent 官方 DeepSeek 配置](../output/playwright/ui-new-task.png)

### 3.2 模板中心

![模板中心，active 可生产与 draft 安全摘要并列](../output/playwright/ui-template-center.png)

### 3.3 任务中心

![任务中心，Case 粒度筛选及 URL 持久化](../output/playwright/ui-task-center.png)

### 3.4 Case 三泳道

![真实普通 Case 的六个 Agent Turn、局部返修、新冷审和最终交付](../output/playwright/ui-case-swimlane.png)

### 3.4.1 390px Case 页

![390px 下完整显示 Case ID、标题、操作区和 tabs，三泳道在自身容器横向滚动](../output/playwright/ui-case-swimlane-mobile.png)

### 3.5 Turn 证据抽屉

![真实定点返修 Turn 的业务输入、脱敏模型输入、默认折叠 Thinking、输出与路由](../output/playwright/ui-turn-evidence-drawer.png)

### 3.6 歌词产物与行级 Diff

![本次真实普通 Case 的 v1/v2、仅第11行 Diff、审核 Session、冻结门禁和最终交付](../output/playwright/ui-lyrics-artifacts.png)

## 4. 正常真实 Pi Case

- Case ID：`case-20260729-191241-25ae46`
- Agent 关键输入和输出：见 4.1–4.2。
- 返修前完整歌词：v1，见 4.2。
- 返修后完整歌词：v2，见 4.2。
- 最终完整歌词：与 v2 一致，见 4.2。
- Session 变化：生成 Session 复用；审核从 `v1__2897` 切换到新冷 `v2__45ff`。
- 路由：`user → supervisor → generator → reviewer v1 → generator → reviewer v2 → supervisor → delivery`。

### 4.1 冻结输入与模型

- Case：`case-20260729-191241-25ae46`
- 模板：`mountain-song/v1`
- 金句：`你追我赶把活计忙`
- 意象：`采茶`
- 避免词：`城市`
- 韵脚：`ang`
- 最大返修次数：`3`
- 总控、生成、审核：均为官方 provider `deepseek`、模型 `deepseek-v4-flash`、Thinking `high`。

完整参考歌词：

```text
清早太阳照山岗
阿哥挑担过石梁
阿妹采茶山坡上
对歌阵阵绕村庄
月儿弯弯挂山梁
哥在坡上赶牛羊
妹在溪边洗衣裳
情歌对唱响四方
你追我赶把活计忙
赶上时节播春光
田间地头播希望
汗水浇出丰收粮
你追我赶把活计忙
阿郎收工歌声扬
阿妹摆桌饭菜香
幸福日子万年长
```

### 4.2 真实路由、Session 与模型回执

- `user → supervisor`：`case-20260729-191241-25ae46__supervisor`
- `supervisor → generator`：`case-20260729-191241-25ae46__generator`
- `generator → reviewer v1`：冷 Session `case-20260729-191241-25ae46__reviewer__v1__2897`
- `reviewer v1 → generator`：`REPAIR / LOCAL / affected_lines=[11]`，复用同一生成 Session。
- `generator → reviewer v2`：新冷 Session `case-20260729-191241-25ae46__reviewer__v2__45ff`
- `reviewer v2 → supervisor → delivery`：`APPROVE / NONE / []` 后由同一总控 Session 终审交付。
- 六个 Turn 的 `pi_model` 事件均记录 `deepseek/deepseek-v4-flash`，没有 `opencode-go`。

总控真实业务输出：

```text
物料已整理：参考歌词为16行山歌风格对唱，golden_line“你追我赶把活计忙”需出现在歌词中，意象围绕采茶场景，押ang韵，避免出现“城市”相关词汇。请生成4×4结构（16行）的歌词。
```

生成 Agent 完整 v1：

```text
朝阳洒满采茶岗
阿哥挑担上山梁
阿妹采茶双手忙
对歌绕山情意长

采得新芽满山香
双手翻飞采茶芳
茶篓装满心欢畅
汗水换来好时光

你追我赶把活计忙
问声阿妹心可慌
哥在前头开山梁
妹随后采茶满筐

你追我赶把活计忙
收工回家踏月光
满桌饭菜味道香
幸福日子万年长
```

v1 冷审指出第 11 行“哥在前头开山梁”存在动词和宾语搭配不当，并且在采茶动作链中无工具或前置动作支撑；其余 15 行无阻塞。代码生成只允许第 11 行，锁定第 1–10、12–16 行。

唯一行级修改：

```diff
- 第11行 哥在前头开山梁
+ 第11行 哥在前头采茶忙
```

生成 Agent 完整 v2，也是最终交付歌词：

```text
朝阳洒满采茶岗
阿哥挑担上山梁
阿妹采茶双手忙
对歌绕山情意长

采得新芽满山香
双手翻飞采茶芳
茶篓装满心欢畅
汗水换来好时光

你追我赶把活计忙
问声阿妹心可慌
哥在前头采茶忙
妹随后采茶满筐

你追我赶把活计忙
收工回家踏月光
满桌饭菜味道香
幸福日子万年长
```

最终证据：

```text
status=delivered
phase=delivered
content_version=2
repair_count=1
turn_count=6
review.decision=APPROVE
final_lyric=<完整 v2>
```

v1、v2 的公共硬门均全部通过：16 行、4×4、金句仅在 9/13 行、无标点、无非金句重复、无禁词、避免词低于限制。返修门禁记录 `allowed_lines=[11]`、`changed_lines=[11]`、`locked_lines_unchanged=true`、`changed_only_allowed=true`。

### 4.3 官方 DeepSeek Pro 失败对照

此前从同一真实 UI 创建的 `case-20260729-185302-ac834b` 使用三 Agent `deepseek/deepseek-v4-pro · high`。它生成 v1 并通过全部硬门，但首个冷审核只输出自然语言“结论：通过”，未满足唯一机器协议，系统记录 `semantic_output_invalid`。通过 UI 人工继续产生的新冷审核 Session 仍输出 prose；人工继续合同不会把任意文本注入 review 决策，因此终态为 `waiting_human / human_required / final_lyric=null`。

这个失败对照说明官方 DeepSeek provider 可真实调用，但模型协议遵循仍有随机性；生产台没有把文本“通过”伪装成可交付状态。它不影响第 4.1–4.2 节 Flash Case 的真实交付事实。

## 5. NEG-PH009-L4

- Case ID：`NEG-PH009-L4`
- 问题行：第 4 行。
- 冻结行检查：第 1、2、3、5–16 行逐字不变。
- 新审核 Session：`NEG-PH009-L4__reviewer__v2`
- 真实生成返修：`心里头想那个我的郎` → `心里头想着我的郎`
- 结果：新冷审 `APPROVE`，硬门通过。

执行：

```bash
.venv/bin/python scripts/run_real_neg_ph009_l4.py
```

结果来自 `reports/NEG-PH009-L4_real.json`：

- 冷审 v1：`REPAIR / LOCAL / affected_lines=[4]`
- 生成返修：只允许第 4 行；锁定第 1、2、3、5–16 行。
- 行级差异：`心里头想那个我的郎` → `心里头想着我的郎`
- `changed_lines=[4]`、`locked_lines_unchanged=true`、`changed_only_allowed=true`
- 公共硬门全部通过。
- 新冷审 v2：`APPROVE / NONE / affected_lines=[]`
- 生成合同失败：`[]`

Session 与真实模型：

- `NEG-PH009-L4__reviewer__v1`：`opencode/deepseek-v4-pro`
- `NEG-PH009-L4__generator`：`opencode/deepseek-v4-flash`
- `NEG-PH009-L4__reviewer__v2`：`opencode/deepseek-v4-pro`

以上不是从静态 profile 推断：本次运行的 `reports/NEG-PH009-L4_real.json.pi_model_receipts` 已逐阶段固化实际 `pi_model` 回执，并且只保留 `provider`、`model` 两个白名单字段。三次回执均不是 `opencode-go`，artifact 不包含 credential、Token、授权头、Session 文件路径或其他 Pi payload。该 profile 和第 4 节正常 Case 使用的官方 `deepseek` provider 不同；逻辑路由为“冷审 v1 → 生成定点返修 → 新冷审 v2”。

返修前：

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

返修后及 v2 冷审通过的最终版本：

```text
山风吹过青石坡
阿妹河边洗衣裳
木槌声声催日落
心里头想着我的郎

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

NEG 证明真实 Pi 的局部识别、单行返修、冻结比较和新冷审链路可工作；它是固定验收夹具，不等于普通服务 Case 的端到端交付。

## 6. 安全与隐私检查

- draft 暴露检查：只展示安全摘要，不请求 Runtime、Skill 或版本详情。
- 模型输入脱敏：证据抽屉只展示脱敏后的实际模型输入。
- 默认 Thinking 折叠：真实浏览器已确认。
- loopback：服务绑定 `127.0.0.1:8791`。
- 页面展示“脱敏后的实际模型输入”，Thinking 默认折叠；截图和报告未记录 API Key、Token、授权头或原始凭证。
- Case 列表与公开摘要检查未发现敏感键外泄。
- Draft 模板详情只展示安全摘要，不请求 Runtime、Skill 或版本详情。
- 相对保护基线 `f4a4504` 审计：`app/pi_stream.py`、`app/prompts.py`、`app/state.py`、`app/validator.py`、`app/template_gate.py` 和 `templates/mountain-song/versions/v1` 的 Skill/Prompt 路径均无变更。
- `app/orchestrator.py` 仅保留任务既有允许范围内的公开摘要、输入更新时间和列表状态投影差异；没有修改调度、硬门、返修或交付逻辑。

## 7. 未解决问题

- 问题：Flash Case 已真实交付，但 Pro Case 没有稳定遵守唯一机器结论协议；后者正确停在 `human_required`。
- 影响：模型协议可靠性仍有波动，一次成功样本不能代表长期通过率。
- 后续建议：单独统计各官方模型的协议失败率，在不放宽 fail-closed 的前提下增强提示或语义适配，并持续用 fresh Case 验证。

其他证据边界：

1. 本次普通 Case 和 NEG 夹具各自都有真实单行返修，但它们是两条独立证据链，不能混合 Session、provider 或 Diff。
2. `NEG-PH009-L4` 使用脚本冻结的 `opencode` DeepSeek profile，不是普通 Case 的官方 `deepseek` provider；报告已分开陈述。
3. 浏览器截图证明渲染结果，不证明所有数据状态；自动化测试证明机制，不证明生产内容质量。
4. 最终歌词仍需人工生产审阅；硬门、新冷审、总控交付和绿灯测试都不能替代版权、相似度与业务审美判断。
