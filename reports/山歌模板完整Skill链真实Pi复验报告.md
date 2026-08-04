# 山歌模板完整 Skill 链真实 Pi 复验报告

验收日期：2026-07-28  
分支：`codex/pi-swimlane-lite`  
模板：`mountain-song/v1`  
Case：`case-20260728-154546-15d913`

## 结论

山歌模板已经不再依赖单一压缩版生成 Skill。模板构建脚本从原始 Skill 目录复制并校验以下链条：

`shan-song-event → shan-song-arc → shan-song-compose → shan-song-line-revise`

生成 Agent 的系统提示词包含上述完整内容，并在末尾明确 Lite 输出边界：中间 JSON/合同由中间件解析和校验，Agent 只专注对标分析、场景构建、歌词生成或定点返修。审核 Agent 加载完整的 `shan-song-unity-review`，独立审核同一版本。

本次使用真实 Pi，模型为 `opencode/deepseek-v4-flash`，Pi 版本 `0.81.1`，未使用模拟模型输出。Case 最终状态为 `evaluation_complete`，经历 1 次公共硬门返修，v2 通过独立审核。

## 页面截图

![山歌模板真实 Pi 验收泳道](../output/playwright/template-mountain-ph009-evaluation.png)

该截图展示固定三泳道、每轮消息卡、默认折叠的模型输入/思考、返修版本与行级差异。最新 Case 的机器证据保存在：

`.runtime/template-evaluations-final/case-20260728-154546-15d913/journal.jsonl`

## 模板来源与提示词注入证据

模板目录中的 `skill-sources.json` 记录了每个源文件的绝对来源和 SHA-256：

- 生成链：`shan-song-analysis-generate`、`shan-song-event`、`shan-song-arc`、`shan-song-compose`、`shan-song-line-revise`
- 审核链：`shan-song-unity-review`

运行时把 Case 模板快照中的完整复合 Skill 读入 `system_prompt`，而不是只传 `--skill` 名称。真实 Journal 中：

```text
generator skill: shan-song-analysis-generate
generator skill_path: runtime_bundle/skills/generator/SKILL.md
generator system_prompt chars: 32086
generator markers: Shan Song Event=1, Shan Song Arc=1,
                   Shan Song Compose=1, Shan Song Line Revise=1,
                   Final platform instruction=1
reviewer skill: shan-song-unity-review
reviewer system_prompt chars: 17482
reviewer markers: Shan Song Unity Review=1, Final platform instruction=1
```

因此这次生成不是“单次调用 + 一个简短提示词”冒充 Skill，而是把原始业务 Skill 的内容和顺序冻结到 Case，再由 Pi 完成一次业务调用；协议提取、路由、硬门和返修范围仍由中间件负责。

## 实际业务输入

```json
{
  "reference_lyrics": "山风吹过青石坡\n阿妹河边洗衣裳\n隔岸歌声随水响\n月光照在山梁上",
  "golden_line": "我的那个心上人",
  "imagery": ["青石坡", "河水", "月光"],
  "avoid_terms": ["永远", "注定"],
  "rhyme": "ang"
}
```

## Agent 关键输入和输出

总控输出第一跳：`SEND_GENERATOR`。生成 Agent 初始输入包含完整参考歌词、金句、意象、规避词、韵脚，且 `previous_lyric: null`。v1 被代码硬门拒绝；中间件生成 RepairTicket，仅允许修改第 4、8、9、12、13、16 行。生成 Agent 在同一 Session 中返修 v2。审核 Agent 对 v2 使用新的冷审 Session，输出 `APPROVE`；总控最后输出 `DELIVER`。

硬门结果：16 行、四段四行、金句只在第 9/13 行、无标点、无重复、规避词命中数为 0，且 `locked_lines_unchanged: true`、`changed_only_allowed: true`。

## 返修前完整歌词（v1）

```text
山风漫过青石坡
河水哗哗洗衣裳
对岸歌声绕山梁
我的那个心上人响响

阿妹低头捶衣裳
手搓白布水花亮
山风过岭来传声
我的那个心上人回淌

月光照亮半坡亮
青石板上影子长
隔河应声暖胸膛
我的那个心上人烫烫

月落坡前湿衣裳
青石坡上微光亮
山风一卷人更望
我的那个心上人长响
```

## 返修后完整歌词（v2）

```text
山风漫过青石坡
河水哗哗洗衣裳
对岸歌声绕山梁
山歌顺着河坡淌

阿妹低头捶衣裳
手搓白布水花亮
山风过岭来传声
传声落地山回响

我的那个心上人
青石板上影子长
隔河应声暖胸膛
一声一应心头亮

我的那个心上人
青石坡上微光亮
山风一卷人更望
望到天边山影亮
```

## 最终完整歌词

最终交付歌词与 v2 相同，即上面的 16 行版本。Case 状态为 `evaluation_complete`，评估路由为 `evaluation_result`，没有产生生产交付副作用。

## Session 变化

```text
总控：case-20260728-154546-15d913__supervisor（Case 内持久）
生成：case-20260728-154546-15d913__generator（v1→v2 保持不变）
审核：case-20260728-154546-15d913__reviewer__v2__64ef（v2 新建冷审 Session）
```

v1 在公共硬门阶段被拦截，因此没有把未通过版本送入审核；每个实际审核版本仍使用独立审核 Session。

## 未解决问题

- 当前真实可用模型仍是 `opencode/deepseek-v4-flash`；本次没有新增官方 DeepSeek provider/auth 配置。
- `young-contemporary/v1` 仍保持 `draft`，没有把未验收风格模板标为可生产。
- 页面截图沿用已有模板验收截图；本次新增的完整 Skill 注入证据以 Case Journal 和本报告为准。
