# Pi Swimlane Lite 风格模板运行时 Spec

状态：Implementation Ready（对抗审查 Round 7 APPROVED）
版本：2026-07-30 / v1.4
分支：`codex/pi-swimlane-lite`

## 1. 依据与优先级

本文件是风格模板运行时的直接实施合同。出现冲突时按以下顺序处理：

1. `../../PLAN.md`，尤其是 2026-07-30 dated amendment
2. `docs/superpowers/specs/2026-07-30-supervisor-semantic-adjudication-design.md`
3. `docs/superpowers/specs/2026-07-30-progressive-skill-disclosure-design.md`
4. 本文件
5. `docs/superpowers/plans/2026-07-27-style-template-runtime-plan.md`
6. `docs/superpowers/specs/2026-07-27-style-template-runtime-design.md`
7. `docs/superpowers/plans/2026-07-27-style-template-runtime-review-log.md`

2026-07-30 修订替换内容 Agent 输出解释、总控裁决、动作、路由边界、Skill
加载方式和单 Turn 执行模型。输入 Schema、公共硬门、模板门禁、版本快照和验收
证据等未被明确替换的条款继续有效。

不得修改仓库外或现有 Supervisor Runtime。所有新能力必须留在
`pi-agent-swimlane-lite/` 内。

## 2. 产品合同

### 2.1 固定平台能力

- 固定总控、生成、审核三个 Agent。
- 所有模板固定输出 16 行、四段、每段四行。
- 总控与生成在 Case 内保持 Session；每个歌词版本使用新的审核 Session。
- 所有生成和审核 Agent 的完整自然输出都必须原样返回总控；总控逐轮决定业务
  下一跳。
- 路由固定为：总控初始化 → 生成 → 总控接收生成原文并提交歌词 artifact →
  公共硬门 → 模板门禁 → 总控裁决 → 冷审 → 总控接收审核原文并裁决 →
  返修或交付。
- 公共硬门或模板门禁失败只形成确定性门禁事实和返修范围建议并返回总控，不得由
  代码直接调用生成 Agent。
- 代码拥有状态、阶段允许动作、返修权限、冻结行和交付否决权；总控拥有业务语义
  和下一跳裁决权。
- 代码不得解析生成正文来猜测歌词，也不得解析审核正文来判断通过、返修、范围或
  问题行。
- 生成和审核 Agent 不承担机器可解析的业务控制合同；总控只能通过唯一终止工具
  `propose_supervisor_action` 提交动作提案。提案本身没有业务副作用；只有
  Orchestrator 在 Attempt 取得可信 `agent_settled_observed` 且退出后证据已封存，
  才能原子校验并提交状态变化。
- Agent 启动时只接收当前角色可用 Skill 的名称、Description、适用阶段和顺序，
  完整正文由 Agent 在需要执行对应阶段时从 Case 私有运行包按需加载。
- 代码必须记录实际 Skill 加载事件；模型自述“已使用 Skill”不能作为证据。
- 生成持久 Session 可复用已加载的同摘要 Skill；每个审核冷 Session 必须独立加载
  审核 Skill。
- 一次 Agent Turn 可以在同一 Pi 进程、Attempt 和 Session 内包含多个模型 Step
  和工具 Step；thinking delta 不能冒充多次模型调用。
- 生成 Agent 可以保存和读取 Case 私有 StageArtifact，但这些中间产物不能直接
  创建正式歌词版本、审核结论、路由或交付。
- Agent Loop 必须受角色级模型 Step、工具调用、Token、墙钟和无进展重复预算
  约束；预算耗尽的 Turn 为 incomplete。
- 模型只可在 Case 创建时覆盖；创建后冻结。

### 2.2 模板能力

模板版本运行包只能声明：

- 受限输入 Schema。
- 生成与审核 Skill。
- 生成与审核风格 Prompt。
- 可选确定性 Validator。
- 三 Agent 推荐模型和 thinking。
- 低于平台硬上限的 Agent Loop 默认预算。
- 阶段 Artifact 类型、必经阶段，以及从平台角色工具集合中继续删减的 allowlist。
- 自动化 fixture。

模板不得改变总控 Skill、Agent 数量、路由、Session 策略、公共硬门或状态机。
模板不得注册工具 Schema、工具实现或新增任何平台角色未批准的工具；模板声明只
能做集合减法。

### 2.3 第一版模板

- `mountain-song/v1`：active，迁移现有山歌能力。
- `young-contemporary/v1`：draft，18–30 岁现代中文流行歌词；在用户真实生产输入
  验收前不得 active。

### 2.4 内容输出与总控动作

- 生成 Agent 通过平台工具
  `submit_lyric_candidate(lines[16], skill_use_lease_ids)` 保存不可变
  `LyricCandidateArtifact`；生成原文另存为不可变 `AgentRawOutput`。总控只可在
  动作提案中引用 `candidate_artifact_id + content_digest`，不得复制或重写 16 行。
- 审核完成原文保存为不可变 `ReviewArtifact`，不要求 `decision`、`scope`、
  `affected_lines` 或固定 JSON。
- 总控读取完整 artifact、门禁事实、版本和 Session 后，只能调用
  `propose_supervisor_action(action, args, decision_nonce)`；其中 `action` 只能为：
  `send_generator`、`accept_generated_lyric`、`send_to_review`、
  `request_local_repair`、`request_structural_repair`、
  `request_input_repair`、`deliver` 或 `ask_human`。
- 动作参数只表达执行意图；总控的公开裁决说明单独保存。不得从总控长篇正文猜测
  默认动作。
- partial、incomplete、超时、取消、孤儿、非法动作、陈旧版本和错误路由不得继续
  流转。
- 只有进程退出码 0、收到可信 `agent_settled_observed`、完成
  `AttemptEvidenceSealed`、无 pending tool/retry/compaction、
  BusinessTurn 累计预算未超限的唯一 winning Attempt 才可 completed。
  生成/审核自然输出 Turn 最后 assistant 必须 `stopReason=stop`；总控 terminating
  proposal Turn 最后 assistant 必须 `stopReason=toolUse`，且只有一个成功并
  `terminate=true` 的提案工具结果，之后不得有 LLM follow-up。`agent_end` 仅是
  生命周期事件。

## 3. 输入合同

模板输入固定使用以下五字段：

| 字段 | JSON 类型 | 必填 |
|---|---|---|
| `reference_lyrics` | string | 是 |
| `golden_line` | string | 否 |
| `imagery` | string[] | 否 |
| `avoid_terms` | string[] | 否 |
| `rhyme` | string | 否 |

规范化顺序：

1. 校验原始 JSON 类型和大小。
2. 字符串执行 NFC 和 trim。
3. 数组去空并按首次出现顺序去重。
4. 规范化 JSON 再次执行 Schema 校验。
5. 缺失或空 `golden_line` 在 JSON 中保持缺失，只在 typed runtime object 中变为
   `None`。

受限 Schema 使用 JSON Schema 2020-12 的 object/string/string-array 子集；禁止
`$ref`、`pattern`、`format`、组合器和条件关键字。Schema 最大 64 KiB、最多
16 字段、嵌套深度最多 3。

## 4. 公共门禁合同

- 有金句：第 9、13 行完整等于金句，其他位置不得出现。
- 无金句：不运行金句位置门禁，第 9、13 行正常创作。
- 规避词执行 NFC、trim、去空、去重。
- 每行从左到右扫描；同位置优先最长词，等长按用户输入顺序。
- 总命中 0–4 次通过，达到 5 次失败。
- 返修选择足以把总命中降到 4 的最少行；并列时选择字典序更靠后的行号集合，
  优先冻结早期内容。
- 返修后重新运行全部公共硬门和模板门禁。

## 5. 模板目录合同

```text
templates/<template_id>/
├── template.json
├── acceptance/<version>/attestation.json
└── versions/<version>/
    ├── manifest.json
    ├── input.schema.json
    ├── skill-policy.json
    ├── skills/generator/<skill-name>/SKILL.md
    ├── skills/reviewer/<skill-name>/SKILL.md
    ├── prompts/generator.md
    ├── prompts/reviewer.md
    ├── validators/validator.py
    └── fixtures/
```

`versions/<version>/` 不可原地修改。`template.json` 保存版本状态、默认版本和验收
引用。draft-only 模板可没有 `default_version`，但必须有
`development_version`。

上述多 Skill 目录适用于采用 2026-07-30 渐进式披露合同的新模板版本。既有
mountain-song v1 的单一角色 Skill 作为历史运行包继续只读兼容，但不能原地改造成
新结构，也不能作为新模板版本的激活依据。

扫描限制：

- 只允许普通文件，拒绝 symlink、特殊文件和 `st_nlink > 1` 的文件。
- 最多 128 文件、单文件 1 MiB、总计 8 MiB。
- 所有相对路径必须位于版本目录内。
- 单个模板非法只禁用该模板，不影响服务启动。

## 6. Case 类型与状态

新 Case 必须记录：

- `case_kind`
- `creation_schema_version`
- `template_id/template_version/template_digest` 或 `legacy_bundle_digest`
- `platform_runtime_contract_version/platform_runtime_contract_digest`

Case 类型：

- `template_production/template-case-v1`
- `template_evaluation/template-case-v1`
- `legacy/legacy-v1`
- 缺少 creation schema 的旧目录只读解释为 `historical_legacy`

新增状态：

- `evaluation_complete`：evaluation 模式总控给出 `DELIVER` token 且完整生产交付
  谓词为真；不执行实际交付副作用。
- `quarantined`：可恢复 Case 的快照或运行合同损坏；所有执行动作被拒绝。

所有既有终态在合同不兼容时保持原状态，只增加只读 warning。

## 7. 原子发布与完整性

Case 创建必须：

1. 在目标根目录创建权限 0700 的同级临时目录。
2. no-follow 复制普通文件，复制前后比较 stat。
3. 只校验私有副本。
4. 使用按相对路径排序的长度分帧字节流计算 SHA-256。
5. production 在发布锁内重读 active attestation 并要求摘要一致。
6. 在临时目录写入并 fsync input、provenance、`case_created` journal、初始状态和
   `ready_to_publish` marker。
7. 将运行快照设为只读，原子 rename，fsync 父目录，再原子更新索引。
8. 每次 Agent、门禁和 delivery 前重算运行快照摘要；不一致立即 quarantine。

遗留 ready 临时目录按 production、evaluation、legacy 三类谓词分别恢复；不满足
恢复谓词的目录移动到 `orphaned-case-builds/`，不得静默删除。

## 8. 模板 Validator Worker

- Validator 是受信任 Git 代码的故障隔离 Worker，不是恶意代码安全沙箱。
- 仅传入规范化输入、完整歌词、内容版本、公共硬门摘要。
- 配置 Validator 时 `checks` 至少一项；平台重算 `all(check.passed)`。
- local 失败必须给出 1–16 的非空行号；structural 固定开放 1–16；通过项不得
  声明问题行。
- 默认墙钟 10 秒、CPU 5 秒、内存 256 MiB、进程数 8、stdout/stderr 各 1 MiB。
- 超时、崩溃、非零退出、非法 JSON 和合同不一致进入 waiting_human。
- 对应 blocking code 只允许 `retry_gate` 或 cancel，不能跳过门禁进入审核。

## 9. API 合同

- `GET /api/templates`
- `GET /api/templates/{template_id}`
- `GET /api/templates/{template_id}/versions/{version}`
- `POST /api/template-cases`
- `POST /api/cases` 保持 legacy 请求合同

模板 API 不返回 Prompt/Skill 正文、绝对路径或认证信息。普通 API 只能创建
active production Case；draft evaluation 只能通过离线 CLI。

## 10. 实施文件映射

新增：

- `app/template_schema.py`：Schema 子集、输入规范化。
- `app/template_registry.py`：扫描、发布状态、公开目录。
- `app/runtime_bundle.py`：摘要、复制、原子发布、完整性校验。
- `app/skill_catalog.py`：frontmatter、角色 allowlist、阶段顺序、Artifact 和预算
  策略。
- `app/agent_steps.py`：Turn 内模型/工具 Step、计数、terminal 与预算状态。
- `app/stage_artifacts.py`：Case 私有阶段产物、摘要、来源和角色访问控制。
- `app/capability_broker.py`：Attempt capability、唯一写入、幂等事务、commit
  marker、Attempt ledger 和 durable receipt。
- `app/dispatch_outbox.py`：总控 Decision/state/command 原子提交、确定性 command
  ID、崩溃恢复重放和下游幂等 ACK。
- `platform_extensions/case_agent_tools.ts`：平台拥有、Git 固定的工具定义；只通过
  Orchestrator capability broker 加载 Skill、保存/读取当前 Case 阶段 Artifact
  和提交歌词候选。extension 不位于模板或 Case bundle，不能直接写 Case 文件。
- `app/template_gate.py`：Worker 输入输出、进程限制、检查不变量。
- `app/case_index.py`：全量轻量索引与目录对账。
- `scripts/template_cli.py`：validate/list/evaluate/activate。
- `templates/mountain-song/...`
- `templates/young-contemporary/...`
- 对应 `tests/test_template_*.py`。

修改：

- `app/config.py`：RoleProfile 使用 Case 快照 Skill/Prompt。
- `app/pi_stream.py`：只传入当前角色的 Case 私有 Skill 目录，关闭全局 Skill 和
  内置工具，显式加载平台 extension，启用覆盖 Pi 内置名的受限 `read` 和角色窄
  工具，并将真实模型/工具事件归入同一 Turn 的 Step。
- `app/prompts.py`：平台 Prompt 与模板 Prompt 固定组合。
- `app/validator.py`、`app/validation_adapter.py`：可选金句和规避词阈值。
- `app/contracts.py`：新 Case 仅保留总控窄动作和 artifact 校验；生成/审核正文
  解析器降为历史 Case 只读兼容。
- `app/state.py`：evaluation/quarantine、总控阶段动作矩阵与 blocking action
  matrix。
- `app/orchestrator.py`：Case 类型、内容输出回总控、Agent Loop terminal、阶段
  Artifact、预算、门禁事实、总控裁决、快照重验和索引恢复。
- `app/server.py`：模板查询和创建 API。

## 11. TDD 与提交顺序

每阶段必须先写行为测试并看到预期失败，再写最小实现：

1. Spec 提交。
2. Schema、注册器、CLI 静态校验。
3. 公共门禁。
4. Validator Worker。
5. 原子 bundle、索引与恢复。
6. RoleProfile、Prompt、Pi 与编排器接线。
7. 模板 API。
8. mountain active 模板。
9. young draft 模板。
10. 自动化与真实 Pi 验收报告。

每阶段独立 Git 提交，不合并为一个大提交。

总控语义裁决修订按其设计文档第 12 节另行实施；不得只放宽
`parse_review_result()` 正则并宣称完成。

Agent Loop 与 Skill 渐进式披露修订按其设计文档第 15 节实施；不得继续把聚合
Skill 完整正文内联到每轮 system prompt，不得只展示 Skill 名称而没有真实加载
工具事件，也不得把 thinking delta 或编排器串联的多个单次 Pi 进程冒充同一 Turn
内的多模型循环。

## 12. 完成条件

在称为完成前必须同时满足：

- 全量 Python 与 Node 测试通过。
- 新增高风险测试覆盖原子发布、恢复、snapshot quarantine、空 checks、动作矩阵、
  可选金句、规避词边界和 cold-review Session。
- legacy 页面和 `POST /api/cases` 回归通过。
- mountain-song 正常真实 Pi Case 完整生成、冷审和交付。
- mountain-song 负控发生真实打回、定点返修、冻结行验证和新审核 Session。
- 生成和审核自然输出均完整回到总控，Journal 中可核对原文、总控裁决、动作和
  代码校验结果。
- 初始 system prompt 只包含 Skill 目录和顺序，不包含完整 Skill 正文。
- 受限 `read` 只接受 Pi 原生 Skill catalog 实际披露的 exact canonical absolute
  path 及 manifest 派生的 reference path；其他绝对路径、相对路径和枚举均拒绝，
  公开界面只显示模板相对路径。
- mountain-song 新模板版本按实际阶段加载独立 Skill；初次生成、定点返修和冷审
  均有真实 Pi 加载事件、Session、顺序和 digest 证据。
- 跨 Turn 复用使用当前 Attempt 的 `SkillUseLease` 引用历史不可变
  `SkillLoadReceipt`；compaction、fork、branch change 或 digest 变化强制重读。
  首次受限 `read` 必须在同一事务返回 LoadReceipt 与当前 Attempt UseLease。
- 正常真实生成 Turn 在同一 Pi 进程、Attempt 和 Session 内至少包含两个实际模型
  Step，且中间存在成功工具调用和工具结果。
- 每个 Attempt 启动前重验 Pi 可执行文件版本/SHA-256 与平台 extension digest；
  settled 后封存原始 Pi JSONL transcript 并记录 digest/字节数/event count。
  持续 Session 使用文件 UUID、leaf entry ID、版本化 parent-chain fingerprint、
  首末 entry ID、UTF-8
  `byte_start/end_exclusive` 和原始 prefix SHA-256 checkpoint；证据还包括 PID、
  Attempt、Pi `turnIndex`、`toolCallId` 和 durable receipt。UI 派生日志或 mock
  不算真实证据。
- 平台 extension 仅持有不可伪造的 Attempt capability/context，通过 Orchestrator
  broker 请求写入。Broker 是 Case Artifact 的唯一 writer，按
  `(case_id, turn_id, attempt_id, tool_call_id)` 幂等；同键同 payload 返回同一
  durable receipt，同键异 payload 冲突。receipt 只在 artifact temp fsync、
  rename/parent fsync、prepared journal fsync 和最终
  `durable_receipt_committed` marker fsync 后返回；无 commit marker 的半成品
  恢复为 audit-only。
- StageArtifact 与歌词候选必须记录 `content_version`、模板和平台运行摘要、
  `source_attempt_id`；Attempt 状态与 winner 由独立追加 ledger 表达。只有唯一
  winning completed Attempt 的产物可参与流转，失败 Attempt 产物只保留审计。
- 对标分析、Event、Arc 和中间草稿作为 StageArtifact 持久化；它们不能绕过总控
  创建权威歌词版本。
- Agent Loop 达到模型、工具、Token、墙钟或无进展上限时 fail closed，不能产生
  送审或交付副作用。
- 未授权 Skill、其他 Case Skill、路径逃逸和缺失必需加载事件全部 fail closed。
- 审核输出使用 Markdown、自然段、同时讨论“通过/返修”或不含控制词时，不因
  内容正文格式进入 `semantic_output_invalid`。
- 总控 `deliver` 仅在最新版本、两层门禁、冷审 Session、审核 artifact 和运行
  摘要全部匹配时被代码接受。
- 总控动作的 Decision、Case state 和 DispatchCommand 同事务提交；崩溃恢复只
  在高层 Case status=`running` 下进入明确 pending workflow/dispatch phase，并
  重放已 commit 未 ACK 的 deterministic command；
  下游按 command ID、payload digest 和 expected pending phase/state-version 幂等提交
  effect。`delivered` 只能由 delivery effect 成功事务产生。
- young-contemporary 仅保持 draft；在缺少用户真实生产输入时明确记录未激活原因。
- 报告展示输入、关键 Agent 输出、返修前后及最终完整歌词、Session 变化、模板
  ID/版本/摘要和未解决问题。
