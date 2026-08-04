# 总控语义裁决与内容 Agent 自然输出设计

日期：2026-07-30
状态：Implementation Ready（对抗审查 Round 7 APPROVED）
适用范围：`pi-agent-swimlane-lite/`

## 1. 决策摘要

生成 Agent 和审核 Agent 只负责内容工作，不再承担可被中间件解析的业务控制
协议。两者的完整自然语言输出必须原样保存，并回到总控 Agent。总控 Agent 是
唯一的业务语义裁决者，负责理解内容、判断下一跳并通过唯一终止工具
`propose_supervisor_action` 表达决定。工具只保存动作提案，不直接改变业务状态；
Orchestrator 只在总控 Attempt 取得可信 `agent_settled_observed`、进程退出且
`AttemptEvidenceSealed` 后原子校验并提交提案。

代码不再从生成或审核正文中猜测“歌词在哪里”“通过还是返修”“返修范围是什么”。
代码只负责：

- 保存原始输出和版本化 artifact；
- 执行确定性公共硬门、模板门禁和完整性检查；
- 校验总控动作在当前阶段是否合法；
- 校验 Case、歌词版本、Session、返修预算和冻结行；
- 在交付条件不满足时行使否决权；
- 对 partial、incomplete、超时、非法动作和错误路由 fail closed。

本设计替换以下旧行为：

- 中间件解析生成 Agent 正文并猜测完整歌词；
- 中间件解析审核 Agent 正文并生成 `ReviewResult.decision/scope/lines`；
- 审核打回后由代码直接路由生成 Agent；
- 硬门失败后由代码直接路由生成 Agent；
- 只有“审核通过”才把审核结果送给总控。

## 2. 目标与非目标

### 2.1 目标

1. 让生成 Agent 把注意力用于分析、构建和歌词创作。
2. 让审核 Agent 把注意力用于独立冷审和提供具体证据。
3. 让总控 Agent 读取完整业务上下文并逐轮决定下一跳。
4. 让代码只校验动作与机械事实，不解释内容 Agent 的自然语言语义。
5. 让任何一次状态变化都能追溯到原始输出、总控裁决和代码门禁。

### 2.2 非目标

- 不取消公共硬门、模板门禁、冻结行或交付否决权。
- 不允许总控绕过代码门禁直接交付。
- 不把状态机、版本一致性或安全边界交给模型。
- 不修改仓库外或现有 Supervisor Runtime。
- 不在本次修订中改变固定三 Agent、16 行四段或模板版本规则。
- 不用正则、关键词、分类器或另一次隐藏模型调用替代总控裁决。

## 3. 职责边界

### 3.1 生成 Agent

生成 Agent 接收总控下发的本轮业务输入、当前角色 Skill 目录、当前歌词版本和
返修约束。Skill 目录与正文加载遵循
`2026-07-30-progressive-skill-disclosure-design.md`，不得把全部 Skill 正文内联到
每轮提示。生成 Agent 可以自然表达分析、创作说明和完整歌词，不需要输出 JSON、
`ACTION`、固定标题或其他控制字段。

一个生成 Turn 可以在同一 Pi 进程、Attempt 和 Session 内包含多个模型/工具 Step，
按需加载 Skill 并保存对标分析、Event、Arc 和中间草稿等 StageArtifact。无论
内部有多少 Step，只有终态自然输出回到总控；StageArtifact 不拥有业务路由权。
生成 Agent 必须另用 `submit_lyric_candidate` 保存其最终 16 行候选，总控只引用
候选 ID 与 digest，不能复制或改写歌词。

生成 Agent 不决定：

- 是否进入审核；
- 是否属于局部或结构性返修；
- 是否可以交付；
- 下一跳 Agent。

生成 Agent 在同一 Case 内保持 Session。定点返修时只允许改
`allowed_lines`，其余行逐字冻结。

### 3.2 审核 Agent

审核 Agent 使用每个歌词版本全新的冷 Session。它接收当前唯一歌词版本、审核
Skill 目录、输入快照和门禁事实，按需加载当前版本审核 Skill 后返回自然语言审核
意见。审核意见应尽量说明结论、问题证据和相关行，但不要求满足机器可解析格式。

一个审核 Turn 同样可以包含多个模型/工具 Step，但每个歌词版本只能形成一个
completed `ReviewArtifact`。thinking delta 数量不能作为多次模型调用证据。

审核 Agent 不直接改变 Case 状态，也不直接路由生成 Agent 或触发交付。审核正文中
出现“通过”“返修”或两者的讨论，都只属于 `ReviewArtifact.raw_text`。

### 3.3 总控 Agent

总控 Agent 在 Case 内保持 Session，是唯一的业务语义裁决者。每次内容 Agent
完成后，总控至少读取：

- 本次内容 Agent 的完整原始输出；
- 当前业务输入和模板版本；
- 当前歌词 artifact 与内容版本；
- 公共硬门和模板门禁的结构化事实；
- 当前生成 Session、审核 Session 和审核新鲜度；
- 已使用返修次数、允许行和冻结行；
- 相关历史裁决和 RepairTicket。

总控以自然语言记录公开裁决依据，并且必须通过第 6 节的唯一动作提案合同决定
下一步。
只有总控需要关注控制合同；生成和审核 Agent 不需要关注。

### 3.4 代码

代码拥有确定性事实、状态机和执行权，但不拥有主观业务语义。代码可以判定：

- artifact 是否存在、完整且属于当前 Turn；
- 歌词是否正好 16 行；
- 公共硬门和模板 Validator 是否通过；
- 总控动作是否属于当前阶段的允许集合；
- 动作引用的 Case、版本、Turn、Session 是否新鲜；
- 局部返修是否只修改允许行；
- 返修预算是否足够；
- Agent Loop 是否在预算内正常终止；
- 必需 Skill 加载和 StageArtifact 是否有真实工具证据；
- delivery 联合谓词是否全部满足。

代码还必须判定：

- Attempt 是否收到可信 `agent_settled_observed`、完成
  `AttemptEvidenceSealed`，且不存在 pending tool、retry、compaction；
- 被引用 Artifact 是否来自唯一 winning completed Attempt；
- stateful tool receipt 是否 durable 且幂等；
- 总控最终 tool-call batch 是否只有一个 `propose_supervisor_action`。

代码不得判定：

- 审核正文“实际上”表达通过还是返修；
- 某段自然语言应映射成哪种返修范围；
- 生成正文中哪 16 行“看起来像”最终歌词；
- 总控没有提交动作时应默认路由到哪里。

## 4. 规范流程

### 4.1 主链路

```text
用户输入
  → 总控初始化裁决
  → 生成 Agent
  → 生成候选与原文返回总控
  → 总控引用候选提交动作提案
  → 总控 settled 后代码原子接受提案并创建歌词 artifact
  → 代码运行公共硬门与模板门禁
  → 门禁事实返回总控
  → 总控决定送审或返修
  → 新审核 Session 冷审
  → 审核原文返回总控
  → 总控决定交付、局部返修、结构返修、输入返修或人工处理
  → 代码执行合法性与交付联合谓词
  → 交付或进入下一轮
```

每个生成、审核回合都必须回到总控。代码可以在内容节点之间运行确定性门禁，但
门禁结果只形成事实或阻断，不自行选择业务下一跳。

### 4.2 硬门失败

代码根据失败检查生成确定性的 `GateFacts` 和建议 `RepairScopeCandidate`，然后
返回总控。总控读取当前歌词、失败事实和建议范围，选择局部返修、结构返修或
人工处理。代码不得在硬门失败后直接调用生成 Agent。

若门禁 Worker 超时、崩溃、非法输出或运行合同不兼容，代码立即 fail closed。
此类技术阻断不需要模型解释，按 blocking action matrix 进入
`waiting_human` 或 `quarantined`。

### 4.3 审核返回

只有唯一 winning Attempt 满足
`agent_settled_observed + AttemptEvidenceSealed` 联合谓词的 `completed` 审核 Turn
才能形成 `ReviewArtifact` 并交给总控。
`partial`、`incomplete`、超时、取消、孤儿或非零退出不得继续流转。

无论审核意见看起来通过还是返修，完整原文都必须先到总控。代码不得预先筛掉
任何一种结论，也不得把审核文本中的词语直接写入 Case 决策字段。

### 4.4 返修

总控根据审核原文或门禁事实提交返修动作。代码把合法动作固化为
`RepairTicket`：

- `source_version`
- `scope`
- `allowed_lines`
- `locked_lines`
- `evidence`
- `source_review_artifact_id` 或 `source_gate_result_id`
- `created_by_supervisor_turn_id`

局部返修必须有非空且位于 1–16 的问题行。结构返修固定开放 1–16 行。输入返修
不能自动进入生成。返修后创建新歌词版本，重跑全部门禁，并使用新的审核 Session。

## 5. Artifact 合同

### 5.1 AgentRawOutput

每次 Pi 调用必须持久化：

- `case_id`
- `role`
- `turn_id`
- `attempt_id`
- `session_id`
- `status`
- `raw_text`
- `started_at/completed_at`
- `provider/model`
- `model_step_count/tool_call_count`
- `step_event_refs`
- `stage_artifact_ids`

`raw_text` 不得因解析失败而丢失、截断为摘要或被改写。

### 5.2 StageArtifact

内容 Agent 在 Turn 内保存的阶段产物遵循渐进式披露 Spec，包括来源 Skill、
Session、Turn、Attempt、Step、版本和 digest。StageArtifact 是不可变工作区证据，
不能直接改变 Case 状态，也不能直接成为正式歌词、审核结论或交付结果。

### 5.3 LyricCandidateArtifact

生成 Agent 通过平台 `submit_lyric_candidate` 工具保存：

- `artifact_id`
- `case_id`
- `source_role=generator`
- `source_generator_turn_id/source_generator_session_id`
- `source_attempt_id`
- `content_version_base`
- `lines[16]`
- `canonical_text/content_digest`
- `template_id/template_version/template_digest`
- `platform_runtime_contract_version/platform_runtime_contract_digest`
- `source_skill_use_lease_ids`
- `source_attempt_state_at_write`
- `durable_receipt_id`

候选不创建内容版本、不运行门禁、不路由。只有唯一 winning completed 生成 Attempt
中的候选有资格被总控引用。失败、取消、孤儿或 superseded Attempt 的候选只保留
审计。v2 禁止总控修改歌词；如需修改，必须提议返修并交回生成 Agent。

### 5.4 LyricArtifact

歌词 artifact 只能在 Orchestrator 接受总控的 `accept_generated_lyric` 动作提案
后，由被引用的生成候选原子升级：

- `artifact_id`
- `case_id`
- `content_version`
- `source_generator_turn_id`
- `source_generator_session_id`
- `source_candidate_artifact_id`
- `lines[16]`
- `canonical_text`
- `created_by_supervisor_turn_id`
- `content_digest`

代码校验候选来源、winning Attempt、行数、新鲜度和摘要，并逐字复制候选内容；
不从生成原文自动提取，也不接受总控重传 `lines`。

### 5.5 ReviewArtifact

审核 Turn 完成后，平台把完整原文封装为：

- `artifact_id`
- `case_id`
- `content_version`
- `reviewer_turn_id`
- `reviewer_session_id`
- `source_reviewer_attempt_id`
- `agent_raw_output_id`
- `raw_text`
- `status=completed`
- `content_digest`
- `template_digest/platform_runtime_contract_digest`
- `attempt_transcript_checkpoint_id`
- `deterministic_commit_receipt_id`

`ReviewArtifact` 不要求 `decision`、`scope`、`affected_lines` 或固定 JSON。它只是一份
不可变的独立审核证据。它只在 winner compare-and-set 完成后由 Broker 以
`(case_id, reviewer_turn_id, winning_attempt_id, "review_artifact")` 创建一次。

### 5.6 SupervisorActionProposal 与 SupervisorDecision

`propose_supervisor_action` 首先保存无副作用的 `SupervisorActionProposal`：

- `proposal_id`
- `case_id/session_id/turn_id/attempt_id`
- `decision_nonce`
- `action_name/action_arguments`
- `public_rationale_ref`
- `tool_call_id`
- `payload_digest`
- `durable_receipt_id`
- `status=proposed`

提案成功 receipt 不表示动作已执行。只有 settled 后的 Orchestrator commit 才创建：

每个总控裁决必须单独保存：

- `decision_id`
- `supervisor_turn_id`
- `phase`
- `public_rationale`
- `action_name`
- `action_arguments`
- `referenced_artifact_ids`
- `validation_result`
- `source_proposal_id`

总控自然语言说明与可执行动作必须分开显示和存储。
Proposal 本体不可回写；接受形成 `SupervisorDecision`，拒绝或失去 winner 资格
形成追加式 `ProposalRejected` / `ProposalSuperseded` ledger event。

### 5.7 Artifact 唯一写入与 Attempt 资格

Pi extension 不得直接写 Case。它只持有 Orchestrator 注入并绑定 PID、角色、
Attempt、deadline 和允许工具的不可伪造 capability，通过 IPC 调用
Orchestrator-owned Broker。Broker 是 StageArtifact、LyricCandidateArtifact、
SupervisorActionProposal、ReviewArtifact、LyricArtifact 和 Journal receipt 的
唯一 writer。

所有 stateful tool 使用
`(case_id, turn_id, attempt_id, tool_call_id)` 作为幂等键；同键同 canonical
payload 返回同一 durable receipt，同键异 payload 返回
`idempotency_conflict`。事务顺序必须是 artifact temp fsync → artifact rename
与 parent fsync → append `prepared` journal 并 fsync → 最后 append 唯一
`durable_receipt_committed` marker 并 fsync。只有 commit marker 存在才可返回
成功和恢复可见；无 marker 的文件/prepared event 隔离为 audit-only，不得补发
receipt。

Artifact 至少绑定 content version、模板 digest、平台运行合同 digest 和
`source_attempt_id`，但不保存未来才确定的可变 Attempt 状态。Attempt terminal 与
winner 由追加式 `AttemptTerminal` / `AttemptWinnerSelected` ledger 表达，资格
判断必须 join ledger。BusinessTurn 只能原子选出一个 winning completed Attempt；
其他 Attempt 的产物只保留审计。恢复沿用原 Turn 的 absolute deadline、累计预算
和幂等表，不能通过重启获得新预算或重复提交动作。

## 6. 总控唯一提案工具与动作枚举

总控仅注册一个有终止语义的平台工具：

```text
propose_supervisor_action(action, args, decision_nonce)
```

`action` 使用下列枚举，`args` 按对应小节验证。该工具通过平台 Broker durable 保存
提案，但不改变 Case 状态、不启动 Agent、不创建歌词版本、不运行门禁也不交付。
工具必须设置 terminating；模型调用后不得再输出正文或调用工具。

每个总控 BusinessTurn 只允许一个唯一提案：

- 最终 assistant tool-call batch 必须只有一个 `propose_supervisor_action`，不得有
  sibling `read` 或其他工具；
- 同一 Turn 出现多个提案、提案后又有 assistant 输出、或同时还有 pending
  tool/retry/compaction 时，整个 Attempt invalid；
- `decision_nonce` 在 Case 内唯一；同 nonce 同 payload 幂等返回同 receipt，异
  payload 冲突；
- 工具 receipt 只表示 proposal durable。必须等进程退出码 0、收到
  平台 extension 经 capability 和 durable ACK 保存的
  `agent_settled_observed`，且最后 Pi Turn assistant `stopReason=toolUse`、该
  message 只有这个提案工具、唯一 tool result 成功并 `terminate=true`、之后没有
  LLM follow-up、无 pending 工作且 BusinessTurn 累计预算未超限，Orchestrator
  才能在 Case 锁内原子校验、接受并提交唯一提案；
- settled 前失败、超时、取消、预算耗尽或被其他 Attempt 抢先的提案标记
  rejected/superseded，永不产生业务副作用。

动作枚举如下：

### 6.0 `send_generator`

参数：

- `instruction`
- `source_artifact_id`（初始化时可为空）

本动作只用于把初始化的规范化业务输入交给生成 Agent。返修由代码接受后的
`request_local_repair` 或 `request_structural_repair` 直接调度，不再单独调用
本动作。代码负责绑定 Case 内已有生成 Session。

### 6.1 `accept_generated_lyric`

参数：

- `candidate_artifact_id`
- `content_digest`

仅在候选来自当前 Turn 的唯一 winning completed 生成 Attempt、digest 精确匹配且
尚未绑定 artifact 时允许。接受后逐字升级候选、创建下一内容版本并运行门禁；
它本身不自动送审。

### 6.2 `send_to_review`

参数：

- `content_version`

仅当当前版本两层门禁通过、没有更新版本且没有该版本正在运行或已完成的新鲜审核
时允许。执行时必须创建新的审核 Session。

### 6.3 `request_local_repair`

参数：

- `source_version`
- `lines`
- `instruction`
- `evidence`
- `source_artifact_id`

代码验证行号、预算和来源，并生成冻结行摘要；动作被接受后直接调度同一生成
Session。模型给出的 `lines` 不是最终权限：来源是确定性门禁时，代码可收紧或
否决，不能扩大门禁建议的安全范围；来源是审核 artifact 时，代码仍校验
1–16、非空、版本新鲜度和预算。

### 6.4 `request_structural_repair`

参数：

- `source_version`
- `instruction`
- `evidence`
- `source_artifact_id`

仅在总控明确判断整首结构需要重写且预算允许时执行，开放 1–16 行；动作被接受
后直接调度同一生成 Session。

### 6.5 `request_input_repair`

参数：

- `reason`
- `source_artifact_id`

进入 `waiting_human`，不得自动调用生成 Agent。

### 6.6 `deliver`

参数：

- `content_version`
- `review_artifact_id`

代码必须重新验证第 7 节联合谓词。任一条件不满足即否决，不能降级为“尽量
交付”。

### 6.7 `ask_human`

参数：

- `reason`

进入 `waiting_human`。不存在可根据总控自然语言推断的默认动作。

### 6.8 原子动作提交与调度 Outbox

`propose_supervisor_action` tool handler 绝不直接调度。总控 Attempt 成为 winner
后，Orchestrator 在 Case 锁内用一个 durable transaction 同时：

1. 重验 proposal、winner、阶段、版本、预算、门禁和运行摘要；
2. 追加不可变 `SupervisorDecision`；
3. 高层 Case `status` 继续保持根 PLAN 固定的 `running`；只写入动作对应的明确
   pending `workflow_phase/dispatch_phase` 和新 state version，例如
   `generator_dispatch_pending`、`review_dispatch_pending`、`gate_pending`、
   `repair_dispatch_pending` 或 `delivery_pending`；不得在此处提前写
   `delivered` 或其他 effect-completed 状态；
4. 对需要后续执行的动作写入不可变 `DispatchCommand` outbox；其中
   command 固定包含 `source_case_state_version`、
   `committed_pending_state_version`、action、canonical args、payload digest 和
   target effect type；
5. `command_id` 使用版本化长度分帧 tuple
   `(case_id, source_proposal_id, action_name, canonical_args_digest)` 的 SHA-256，
   禁止裸字符串拼接；
6. 最后写唯一 `supervisor_action_committed` marker 并 fsync。

任一步失败都不暴露新状态或 command。Dispatcher 只消费有 commit marker 的
command，并把同一 `command_id` 传给下游。下游 effect transaction 必须原子验证：

- command ID 与 payload digest 一致且此前没有 effect commit；
- Case 当前正好处于 command 声明的 pending phase/state-version；
- Case 未取消、未失败、未隔离且未进入其他终态；
- source state/version、内容版本和运行摘要仍新鲜。

`state_version` 同时覆盖高层 status、workflow phase 和 dispatch phase，command 的
expected pending version 因任何一层变化都会失效。

验证通过后，同一事务才创建 Turn、审核冷 Session、RepairTicket、歌词版本/门禁
任务或 delivery effect，并推进到对应 running/completed state，最后写
`DispatchEffectCommitted(command_id)`。其中 `delivered` 只能由 delivery effect
成功事务产生，绝不能由 Decision 事务提前产生。

若 command commit 后 Case 被取消或 state/version 漂移，Dispatcher 追加
`DispatchCommandObsoleted` 或 `DispatchCommandRejected` 并 ACK，不执行 effect。
若 effect 已 commit 但 ACK 丢失，重放通过 `command_id` 返回原 effect receipt，
不重复创建任何对象。ACK 使用追加式 `DispatchCommandAcked`，不能回写 outbox。
这样提供 crash-safe 的 at-least-once dispatch 与幂等效果，不虚构进程外
exactly-once。

固定 phase 转换为：

- `generator_dispatch_pending → generator_running`
- `review_dispatch_pending → review_running`
- `gate_pending → gates_running`
- `repair_dispatch_pending → generator_running`
- `delivery_pending → delivered`（仅 delivery effect 成功）

`ask_human` 和 `request_input_repair` 没有外部 effect，Decision 事务直接把高层
status 置为 `waiting_human`，不创建 outbox command。永久 Dispatch 拒绝且 Case
仍为 `running`/原 pending phase 时，确定性运行合同问题进入 `waiting_human` 并写
blocking code；Case/模板/运行摘要损坏进入 `quarantined`。不得永久悬挂 pending。

不得提供正文解析、关键词推断、直接动作工具或“Pi 不支持时”的旁路。若当前 Pi
适配层不能稳定提供唯一 terminating tool、可信 `agent_settled_observed` 和
`AttemptEvidenceSealed` 证据，本 v2 不得
进入生产。

## 7. 代码校验与交付否决权

`deliver` 的联合谓词必须同时满足：

1. Case 处于可交付阶段，未取消、失败、隔离或等待人工。
2. `content_version` 是当前唯一最新版本。
3. 公共硬门和模板门禁均针对该版本通过。
4. `review_artifact_id` 属于该版本。
5. 审核 Turn 为 completed，且审核 Session 是该版本新建的冷 Session。
6. 总控裁决引用了同一版本和同一审核 artifact。
7. 没有未完成 Turn、未解决 RepairTicket 或运行合同漂移。
8. Case 私有模板摘要和平台运行合同摘要仍然一致。
9. 来源总控 Attempt 是唯一 winning completed Attempt，满足
   `agent_settled_observed + AttemptEvidenceSealed` 联合谓词，且提案 durable
   receipt 已验证。
10. BusinessTurn 累计预算未超限，且无 pending tool、retry、compaction 或 queued
    continuation。

代码拒绝动作时必须写入稳定错误码、被拒绝的动作摘要和可公开原因。被拒绝动作
不得产生下一 Agent Turn、歌词版本或交付副作用。

## 8. 状态与允许动作

| 阶段 | 总控允许动作 |
|---|---|
| `initial` | `send_generator`、`ask_human` |
| `generator_candidate_ready` | `accept_generated_lyric`、`ask_human` |
| `gates_passed` | `send_to_review`、`request_local_repair`、`request_structural_repair`、`ask_human` |
| `gates_failed` | `request_local_repair`、`request_structural_repair`、`ask_human` |
| `review_completed` | `deliver`、`request_local_repair`、`request_structural_repair`、`request_input_repair`、`ask_human` |
| `generator_dispatch_pending` | 无总控动作；仅 Dispatcher effect、用户取消、规定的故障处理 |
| `review_dispatch_pending` | 无总控动作；仅 Dispatcher effect、用户取消、规定的故障处理 |
| `gate_pending` | 无总控动作；仅 Dispatcher effect、用户取消、规定的故障处理 |
| `repair_dispatch_pending` | 无总控动作；仅 Dispatcher effect、用户取消、规定的故障处理 |
| `delivery_pending` | 无总控动作；仅 Dispatcher effect、用户取消、规定的故障处理 |

阶段与允许动作由代码计算。上述 pending 值是 workflow/dispatch phase，不扩展根
PLAN 的高层 Case status enum；pending 期间 Case status 为 `running`。总控只在
允许集合内选择；不允许的动作 fail closed。

## 9. Journal 与 UI 证据

Journal 至少新增或稳定化以下事件：

- `agent_raw_output_completed`
- `supervisor_decision_started`
- `supervisor_action_proposed`
- `supervisor_action_accepted`
- `supervisor_action_rejected`
- `lyric_artifact_created`
- `review_artifact_created`
- `gate_facts_created`
- `model_step_started/model_step_completed`
- `tool_call_started/tool_call_completed`
- `stage_artifact_saved/stage_artifact_read`
- `agent_loop_budget_exhausted`
- `dispatch_command_committed`
- `dispatch_effect_committed`
- `dispatch_command_acked`
- `dispatch_command_obsoleted`
- `dispatch_command_rejected`

泳道图必须表现真实因果关系：

- 生成 Agent → 总控 Agent；
- 门禁事实 → 总控 Agent；
- 总控 Agent → 审核 Agent；
- 审核 Agent → 总控 Agent；
- 总控 Agent → 生成 Agent 或最终交付。

详情抽屉分开展示：

1. 内容 Agent 实际业务输入；
2. 脱敏后的实际模型输入；
3. 实时输出/公开思考片段；
4. 内容 Agent 最终原文；
5. 总控读取到的完整证据；
6. 总控公开裁决依据；
7. 总控动作及代码校验结果。
8. 本轮可用 Skill 目录和实际 Skill 加载事件。
9. 同一 Turn 内的模型 Step、工具 Step、StageArtifact 和预算使用量。
10. 每 Attempt 重新验证的 Pi executable/extension digest、封存的原始 transcript
    checkpoint、Session prefix checkpoint、PID、Attempt、Pi `turnIndex`、
    `toolCallId` 和 durable receipt。

UI 不得把审核原文中的“通过”直接渲染成系统 `approved` 状态。系统状态只能来自
代码接受后的总控动作。
UI 对 pending workflow/dispatch phase 统一显示“动作已接受，等待调度”，不得
提前显示下游已开始、审核已创建、门禁完成或已交付。

## 10. 失败、恢复与兼容

- 现有 `parse_review_result()` 和 `ReviewResult` 只可用于历史 Case 只读解释；
  迁移后不得控制新 Case 路由。
- 现有 `parse_generation_result()` 不得控制新 Case 的歌词 artifact 创建。
- 现有 `semantic_output_invalid` Case 不自动改写历史 Journal 或伪造成功。
- 若其审核原文完整且来源可验证，可在迁移后新增一个总控裁决 Turn，引用原
  `ReviewArtifact` 继续；若原审核 Turn 不完整或 Session 证据不足，必须新建冷审
  Session。
- 恢复动作必须保留原错误、原始输出、旧版本和 Session 历史。
- 恢复沿用原 BusinessTurn 的 absolute deadline、累计模型/工具/Token/墙钟预算、
  winning Attempt compare-and-set 和幂等记录；不得新建“免费”预算。
- 新旧 Case 通过 `runtime_contract_version` 区分；旧 Case 保持只读可解释。

## 11. 验收场景

### 11.1 机制测试

1. 审核原文为 Markdown 标题加 `**通过**。整首歌词……`，系统原样交给总控，
   不产生 `semantic_output_invalid`。
2. 审核原文同时讨论“通过”和“返修”，系统不解析；总控仍能提交唯一动作。
3. 审核原文没有任何控制词，但包含清晰证据，仍可形成 `ReviewArtifact`。
4. partial、incomplete、超时和非零退出不形成可供裁决的完成 artifact。
5. 总控提交非法动作、陈旧版本或陈旧审核 artifact 时 fail closed。
6. 总控提交 `deliver` 且全部联合谓词通过时才能交付。
7. 总控提交 `deliver` 但任一硬门失败时被代码否决。
8. 局部返修只修改问题行；其他 15 行逐字冻结。
9. 返修新版本使用同一生成 Session、全新审核 Session。
10. 泳道事件顺序与真实 Journal 一致，不根据文本关键词伪造状态。
11. 同一生成 Turn 内多个模型 Step 与工具 Step 不会提前产生路由副作用。
12. StageArtifact 不能直接创建 `LyricArtifact`、`ReviewArtifact` 或 delivery。
13. Agent Loop 预算耗尽时 Turn incomplete，不能返回总控继续流转。
14. 一个 assistant message 中有多个动作提案、提案有 sibling tool 或提案后继续
    输出时，整个 Attempt invalid 且无业务副作用。
15. `agent_end` 后发生 retry/compaction 时不提前提交提案；必须等待可信
    `agent_settled_observed + AttemptEvidenceSealed` 联合谓词。
16. 失败或 superseded Attempt 的候选、审核 Artifact 和提案都不能流转。
17. 同幂等键同 payload 返回同 receipt，异 payload 冲突；未 durable 的写入在
    恢复后不可见。
18. 总控引用歌词候选 ID 与 digest，系统逐字升级；总控无法用动作参数重写歌词。
19. provider usage 缺失、BusinessTurn 跨 Attempt 累计预算超限或 absolute
    deadline 到期时 fail closed。
20. 在 Decision/state/outbox 任意写入点模拟崩溃，恢复后只重放已 commit 且未 ACK
    的 deterministic command；同一 command 不重复创建 Turn、Session、歌词版本
    或 delivery。
21. command commit 后取消 Case 时 command 被 obsoleted/ACK 且不执行；effect
    成功但 ACK 丢失时重放返回原 receipt；旧 expected pending phase/state-version 的
    command 被拒绝。
22. `deliver` Decision 只进入 `delivery_pending`；只有 delivery effect 成功事务
    能把 Case 置为 `delivered`。
23. 所有 pending 均保持高层 status=`running`；pending phase 不允许新总控动作。
    永久 dispatch 拒绝进入 waiting_human，摘要/快照损坏进入 quarantined，不得
    永久 pending。

### 11.2 真实 Pi 验收

至少运行：

- 一个普通 mountain-song 真实 Case；
- `NEG-PH009-L4` 定点返修 Case；
- 一次真实生成返修；
- 每个歌词版本的新审核 Session 冷审；
- 一条审核自然写成“通过。……”而非固定合同格式的 Case。
- 一个生成 Turn 内至少两次真实模型调用且中间存在成功工具调用的 Case。
- 一个诱导 sibling stateful tool 和重复动作提案的负控 Case。
- 一个 `agent_end` 后 retry/compaction 的终态负控 Case。

报告必须直接展示完整输入、三 Agent 关键原文、总控裁决、代码门禁、返修前后及
最终完整歌词、行级 Diff、Session 变化、路由箭头、Case ID 和未解决问题。
真实证据还必须包含每 Attempt 重新验证的 Pi executable 与 extension digest、
settled 后封存的原始 Pi JSONL transcript digest/字节数/event count、Session
file UUID、leaf entry ID、版本化 parent-chain fingerprint、首末 entry ID、
UTF-8 byte range 与原始 prefix SHA-256 checkpoint、PID、Attempt、Pi
`turnIndex`、`toolCallId` 及 durable
receipt；仅由 UI 或 Journal 派生的数据不算真实多 Step 证据。

## 12. 实施顺序与 Git 回滚点

1. Spec：冻结职责、artifact、动作、状态和验收合同。
2. Artifact 层：原始输出、StageArtifact、`LyricArtifact`、`ReviewArtifact`、
   Journal 事件。
3. Agent Step 层：同一 Turn 的模型/工具循环、terminal 与预算证据。
4. 总控动作层：动作 Schema、阶段允许矩阵和拒绝事件。
5. 编排层：所有内容 Agent 输出回总控，移除内容正文语义路由。
6. 交付与返修层：联合谓词、RepairTicket、冻结行和 Session 新鲜度。
7. UI 层：按真实因果关系调整泳道、Step 时间线和证据抽屉。
8. 自动化机制测试。
9. 真实 Pi 正常 Case、NEG、返修、冷审和多模型工具循环验收。

每一步独立提交。机制测试通过不能替代真实 Pi Case；历史 Case 的兼容展示不能
替代新合同下的新 Case 验收。
