# Agent Loop 与 Skill 渐进式披露设计

日期：2026-07-30
状态：Implementation Ready（对抗审查 Round 7 APPROVED）
适用范围：`pi-agent-swimlane-lite/`

## 1. 决策摘要

生成、审核和总控 Agent 不再在每轮调用前接收其全部 Skill 正文。运行时只在初始
系统提示中披露当前 Agent 可用 Skill 的：

- `name`
- `description`
- 业务阶段与适用条件
- 推荐或必须遵循的顺序
- Case 私有版本标识

Agent 根据当前任务和 Description 自主选择需要的 Skill，并在需要执行该阶段时
按需加载完整 `SKILL.md`。Skill 正文通过 Pi 工具结果进入当前 Session，上下文仍
有效时不要求每轮重复加载。

一次业务 Turn 不等于一次模型调用。运行时必须允许同一个 Agent 在同一个 Turn 和
Session 内完成多次“模型调用 → 工具调用 → 工具结果 → 模型继续调用”，直到产生
一个终态自然输出。编排器不得把每个 Skill 机械拆成新的 Pi 进程或新的 Agent
Turn。

平台必须记录“看到了哪些 Skill、实际加载了哪个 Skill、加载顺序、内容摘要和
所属 Turn”。仅在提示词中声称“请使用某 Skill”不能作为真实使用证据。

### 1.1 三层运行单位

- **Session**：角色的长期对话上下文。总控和生成在 Case 内持久；审核每个歌词
  版本新建冷 Session。
- **Turn**：一次完整业务任务，例如初次生成、一次定点返修或一次冷审。一个 Turn
  只产生一个可提交的终态自然输出。
- **Step**：Turn 内的一次模型调用、工具调用或工具结果处理。一个 Turn 可以包含
  多个模型 Step 和多个工具 Step。

Attempt 仍是对整个 Turn 执行的技术尝试。provider 已知失败后的第二次 Attempt
属于故障重试，不得冒充 Agent 自主迭代。BusinessTurn 的预算、绝对截止时间和
幂等历史跨 Attempt、进程重启和人工 retry 累计，不能因重试归零。

## 2. 当前实现差距

当前运行时同时存在以下行为：

1. `PiStreamRunner` 使用 `--skill` 指向一个角色级聚合 Skill。
2. Pi 使用 `--no-tools`，Agent 无法按需读取其他 Skill。
3. `orchestrator._system_prompt()` 再次读取角色 Skill，并把完整正文内联到每轮
   system prompt。
4. mountain-song 生成 Skill 把 analysis、event、arc、compose 和 line-revise
   多份正文压缩进同一个大文件。
5. 一个业务 Turn 通常只有一次 `message_start`，thinking delta 只是同一次响应的
   流式片段，不是多次模型调用。
6. 当前没有 Case 私有的阶段 Artifact 工具，对标分析、Event、Arc 和中间草稿
   无法作为独立证据保存。
7. 当前没有按角色计算的模型 Step、工具调用和无进展循环预算。

因此当前行为属于“整包预加载”，不是本设计要求的渐进式披露。不得仅删除一处
重复文本后宣称完成；必须有真实 Pi 的多模型 Step、Skill 工具调用、阶段 Artifact
和 Journal 证据。

## 3. 目标与非目标

### 3.1 目标

1. 降低每轮固定上下文和无关指令对模型注意力的占用。
2. 保留原始多 Skill 工作流，而不是继续维护一个复制全部正文的聚合 Skill。
3. 让 Agent 按当前生产阶段选择 Skill，同时遵守模板声明的业务顺序。
4. 保证每次加载都来自当前 Case 冻结的模板版本。
5. 能在 UI 和验收报告中证明实际 Skill 选择与加载过程。
6. 生成 Agent 的持久 Session 能复用已加载的阶段知识。
7. 每个新审核 Session 都独立加载当前版本所需的审核 Skill。
8. 一个 Agent Turn 内可以真实进行多次模型和工具循环。
9. 对标分析、Event、Arc、中间草稿等阶段结果可以被保存、读取和审计。
10. Agent Loop 具备可解释的次数、时间、Token 和无进展上限。

### 3.2 非目标

- 不允许 Agent 从用户目录、全局 Pi 目录或其他 Case 加载 Skill。
- 不允许 Agent 修改 Skill、Prompt 或 Case runtime bundle。
- 不把任意文件系统读取、Bash、编辑或写入能力开放给歌词 Agent。
- 不允许模板通过 Skill 改变三 Agent 路由、状态机或交付门禁。
- 不用模型自述“我已经读过”代替真实工具调用记录。
- 不要求每轮机械重载所有已使用 Skill。
- 不把阶段 Artifact 自动升级为权威歌词版本、审核结论或总控动作。
- 不把多条 thinking delta 当成多次模型调用的验收证据。

## 4. Pi Agent Loop 运行机制

Pi 0.81.1 已支持 Agent Skills 渐进式披露：

1. 启动时扫描显式 `--skill` 路径。
2. 从 frontmatter 提取 `name` 和 `description`。
3. system prompt 只放入可用 Skill 目录。
4. Agent 在任务匹配时通过读取工具加载完整 `SKILL.md`。

### 4.1 Turn 内部循环

每个业务 Turn 只启动一个 Pi `--print` 进程。`--print` 表示非交互运行至终态，
不表示只能调用一次模型。启用工具后，Pi 在同一进程和 Session 内执行：

```text
模型 Step 1：判断当前任务与所需 Skill
  → 工具 Step：受限 read
  → 模型 Step 2：使用 Skill 完成阶段工作
  → 工具 Step：save_stage_artifact
  → 模型 Step 3：选择下一 Skill 或读取已有 Artifact
  → ...
  → 终态模型 Step：输出本 Turn 的自然语言最终结果
```

工具结果返回后必须允许模型继续调用。只有达到第 4.4 节 settled 联合谓词的最后
一条 assistant message 才是 `AgentRawOutput.raw_text`。中间
assistant 文本、thinking 和工具参数都可以记录为 Step 证据，但不得被解析成业务
路由。

编排器不得用“每个 Skill 启动一次新的 `pi --print`”模拟 Agent Loop。这样会打断
Turn 内自主选择，也无法证明工具结果确实回到同一 Agent 上下文。

### 4.2 Pi 命令与工具边界

本系统必须使用这套目录披露能力，但不能直接开放 Pi 的通用文件读取边界。

新运行命令的约束为：

- 使用 `--no-skills`，关闭用户级和项目级自动发现；
- 对当前角色允许的每个 Case 私有 Skill 重复传入 `--skill <path>`；
- 使用 `--no-context-files`；
- 使用 `--no-builtin-tools`，不开放 Pi 通用 bash/edit/write，也不使用 Pi 原生
  通用 `read`；
- 通过显式 `--extension <platform-extension>` 加载平台拥有、Git 固定且不在模板
  或 Case bundle 内的 extension；该 extension 注册同名受限 `read`，覆盖 Skill
  提示所期待的读取语义；
- `--tools` 只允许受限 `read` 和当前角色的平台窄工具；
- 使用 `--no-extensions` 关闭自动发现；模板只能从平台角色工具集合中删除工具，
  不能增加 Schema、实现或 extension 路径；
- Case 记录 Pi executable 版本与 SHA-256、extension SHA-256，并将后者纳入
  `platform_runtime_contract_digest`。

若 Pi 版本或模型不能稳定执行至少一次“模型 → 工具 → 模型”续接，或不能稳定调用
Case 受限工具，该版本不得进入生产。禁止回退成把全部 Skill 正文拼回 system
prompt，也禁止由编排器在模型外部伪造 Step。

### 4.3 Step 识别

- 每个实际 assistant `message_start` 计为一个模型 Step。
- `thinking_start/delta/end` 属于当前模型 Step，不增加模型调用计数。
- 每次 tool call 和 tool result 分别记录工具 Step 边界。
- 同一个 Attempt 可以包含多个模型 Step。
- provider 已知失败触发的新 Attempt 单独计数，并保留之前 Attempt 的 Step。
- Turn 只有在唯一 winning Attempt 满足第 4.4 节 settled 联合谓词后才能
  completed。

Pi 对同一 assistant message 中的 sibling tool call 默认并行执行。任何会写入
Artifact、歌词候选或动作提案的 stateful tool 都不得依赖 sibling 完成顺序：

- 同一已加载 Skill 内的多个 reference `read` 可以并行，但必须先取得第 10 节的
  原子预算预留；
- 读取 `SKILL.md` 会创建 LoadReceipt/pending Lease，不视为纯只读。一个 assistant
  message 只允许一个 `SKILL.md` read；初始有序 workflow 的多个 Skill 必须在不同
  模型 Step 顺序加载，不能作为 sibling 并行；
- `save_stage_artifact`、`submit_lyric_candidate` 和
  `propose_supervisor_action` 必须分别成为该 message 唯一的 stateful tool；
- 同一 message 混合 stateful tool 与任何 sibling tool 时，extension preflight
  扫描完整 tool-call batch 并全部拒绝，不得部分提交；
- Journal 同时记录模型给出的 `source_tool_index` 和实际
  `tool_completion_index`，不能用完成顺序伪造因果顺序。

### 4.4 settled 联合谓词与 winning Attempt

`agent_end` 只表示一次 agent lifecycle 事件，之后仍可能发生 retry、compaction
或队列续接，不能据此完成 Turn。所有 Attempt completed 必须同时满足：

1. Pi 进程退出码为 0；
2. 收到与该 Attempt 对应的可信 `agent_settled_observed`；
3. 进程退出后已创建 `AttemptEvidenceSealed`；
4. 无 pending tool、retry、compaction 或 queued continuation；
5. BusinessTurn 累计模型、工具、Token、墙钟和无进展预算均未超限；
6. 所有 stateful tool 均已返回 durable receipt。

最后 Pi Turn 按类型满足二选一：

- **自然输出 Turn**（生成、审核及不以 terminating tool 结束的 Turn）：最后
  assistant `stopReason=stop`，且没有未决 tool call；
- **总控 proposal Turn**：最后 assistant `stopReason=toolUse`，该 assistant
  message 只包含一个 `propose_supervisor_action`，唯一 tool result 成功且
  `terminate=true`，之后没有 LLM follow-up 或额外 assistant 输出。

不得为了让 proposal Turn 得到 `stopReason=stop` 再触发一次模型调用。

`agent_settled` 证据由平台 extension 的 `pi.on("agent_settled")` handler 在
`ctx.isIdle()=true` 时，通过当前 Attempt capability 向 Broker 提交
`agent_settled_observed` 追加记录。字段固定为：

- `case_id/turn_id/attempt_id/session_id`
- `pid`
- `extension_digest`
- `last_turn_index/last_assistant_message_id`
- `last_raw_event_seq`
- `ctx_is_idle=true`
- `observed_at`
- `capability_id`

幂等键固定为 `(case_id, turn_id, attempt_id, "agent_settled_observed")`。handler
必须等待 Broker 按第 6.5 节流程返回 durable ACK 后才能结束；ACK 丢失时同 payload
重试得到同一 receipt，异 payload 冲突。普通 JSON/stdout 生命周期事件另记为
`pi_agent_settled_raw`，它与 `agent_end`、进程静默或 UI 状态都不能替代可信
`agent_settled_observed`。进程退出码仍由 Orchestrator 独立观察并在 settled
记录之后核对。

handler 运行时不得引用尚未封存的 transcript/session checkpoint。Pi 进程退出且
两个 checkpoint 按第 11 节完成后，Broker 追加 `AttemptEvidenceSealed`，至少绑定
settled receipt、Attempt transcript checkpoint、Session prefix checkpoint、
exit code、最后 raw event seq 和 terminal predicate digest。winning compare-and-set
必须同时验证可信 settled receipt 与 `AttemptEvidenceSealed`。

`AttemptEvidenceSealed` 的幂等键固定为
`(case_id, turn_id, attempt_id, "attempt_evidence_sealed")`。canonical payload
固定包含 Case/Turn/Attempt/Session/PID、settled receipt ID、两个 checkpoint 的
ID/digest/byte 与 event count、exit code、terminal mode、最后 assistant message
ID/stop reason/raw seq、pending work 全零快照、BusinessTurn 累计预算快照与 digest、
Pi executable/extension digest 和 `terminal_predicate_version`。
`terminal_predicate_digest` 对这些字段按键排序、UTF-8、长度分帧后计算 SHA-256。

事务最后写独立 `attempt_evidence_sealed_committed` marker 并 fsync；只有 marker
完整的 record 可参与 winner CAS。同键同 payload 返回同 receipt，异 payload 立即
quarantine；checkpoint 已生成但 sealed ACK 丢失时只允许幂等重放。

一个 BusinessTurn 只能选出一个 `winning_attempt_id`。只有满足上述谓词且经
Orchestrator 原子 compare-and-set 选中的 Attempt 可以 completed；其他 Attempt
即使后来返回成功也标记 `superseded`，其 Artifact 仅供审计。

## 5. Case 受限 Skill Loader

### 5.1 工具语义

平台只提供一种与 Pi 原生 Skill 提示兼容的受限 `read`。不再允许实现自行改用
`load_skill`，避免 `--skill` 提示与实际工具名称漂移。调用形态为：

```text
read(path)
```

Pi 0.81.1 的原生 Skill catalog 在 `<location>` 中披露 canonical absolute path，
并要求相对 reference 解析成绝对路径。因此 `path` 接受且只接受：

- 当前真实 system prompt `<available_skills>` 中披露的精确 canonical absolute
  `SKILL.md` path；
- 已加载 Skill manifest 允许的 reference 相对路径经平台确定性解析后得到的精确
  canonical absolute path。

Broker 必须将输入与 Case 快照 manifest 中预先计算的 allowlist 做字节级精确匹配，
然后以不可伪造 Attempt capability 的 `case_id + role + template_digest` 重新解析
和 no-follow 校验。拒绝未披露绝对路径、相对路径、目录枚举、模糊匹配和任何
allowlist 外路径。绝对宿主路径只进入脱敏前模型私有输入；UI、API 和公开报告只
显示模板相对路径和 digest。

### 5.2 访问边界

Loader 只能读取：

- 当前 Case 的只读 `runtime_bundle`；
- 当前角色目录清单中登记的 `SKILL.md`；
- 已加载 Skill 明确引用且清单允许的 `references/` 文件。

Loader 必须：

- 拒绝未披露或未列入 allowlist 的绝对路径，以及包含 `..`、symlink、hardlink、
  特殊文件或目录逃逸的解析结果；
- 在读取前后验证普通文件和 Case bundle 摘要；
- 校验 Skill 当前 SHA-256 与 Case 快照清单一致；
- 限制单文件和单 Turn 总读取大小；
- 不返回认证信息、宿主机路径之外的内容或其他模板正文；
- 只返回 UTF-8 文本；
- 失败时写入稳定错误码并 fail closed。

### 5.3 加载结果

成功结果至少包含：

- `skill_name`
- `skill_version`
- `skill_digest`
- `role`
- `content`
- `referenced_resources`
- `skill_load_receipt_id`
- `pending_skill_use_lease_id`
- `compaction_generation`

系统不得修改 Skill 正文后再交给模型。路径可在模型私有输入中使用，但 UI 和公开
报告只展示模板相对路径和摘要。不可变 `SkillLoadReceipt` 由 Broker 签发并记录
真实读取时的 Case、角色、Session、Turn、Attempt、模板版本、Skill digest、
Session branch 和 compaction generation；模型不能自行构造。首次受限 `read`
成功时，Broker 必须在同一 durable transaction 中创建当前 Attempt 的
`SkillLoadReceipt` 与 pending `SkillUseLease`，工具结果同时返回两个 ID；任一
创建失败则整次读取失败，不得只返回正文或 LoadReceipt。pending lease 不能用于
Artifact commit。

### 5.4 跨 Turn SkillUseLease

StageArtifact 不直接引用任意历史 LoadReceipt。Broker 为当前 Attempt 签发短期
`SkillUseLease`，它引用一个 `SkillLoadReceipt`，并重新证明：

- Case、角色、Session branch、模板和 Skill digest 相同；
- 当前 compaction generation 与加载时相同；
- Session checkpoint 的消息祖先链仍包含该成功 tool result；
- LoadReceipt 来自当前 Attempt，或来自此前 winning completed Turn；
- receipt 未因 fork、branch switch、Session reset 或运行合同变化失效。

首次读取的 pending lease 不能在 `tool_result` 或 `message_end` hook 激活，因为
这些 hook 运行时 Pi Session entry 可能尚未持久化。平台 extension 只能：

1. 在对应工具轮次 `turn_end` 后，通过 `ctx.sessionManager` 查到已经持久化的成功
   toolResult entry；或
2. 若 turn_end 时仍不可见，在下一次 `before_provider_request` 中阻塞请求并重查。

查到 entry 后，extension 向 Broker durable 追加 `SkillUseLeaseActivated` 并等待
ACK；下一 provider request 只有 activation 成功后才能继续。激活记录必须绑定
`read tool_call_id`、成功 toolResult Session entry ID/raw seq、LoadReceipt 和
当前 Attempt。仅看到 `tool_result`/`message_end` 事件而 Session entry 不存在时
不得激活。Artifact commit 还要验证确定性因果序列：

Activation 使用独立幂等键
`(pending_skill_use_lease_id, "activate")`，不得复用 read tool call 的事务键。
canonical payload 固定包含 Case/Turn/Attempt/Session、read tool-call ID、
LoadReceipt ID、pending Lease ID、持久化 toolResult Session entry ID 与
`toolCallId`、raw seq、compaction generation、leaf entry ID 和 branch fingerprint。
事务最后写 `skill_use_lease_activated_committed` marker 并 fsync；同 payload
重放返回原 activated Lease/receipt，异 payload quarantine。下一 provider request
和 Artifact commit 都只接受 marker 完整的 activation。

```text
read tool_call → successful tool_result → 后续 assistant/model Step
→ save_stage_artifact 或 submit_lyric_candidate tool_call
```

进程退出后的 Session checkpoint 对该 tool-result ancestry 再做最终资格校验；不
满足时相关 Artifact 仅审计、Attempt incomplete。

满足这些条件时，后续生成 Turn 可以不重读 Skill，由 Broker 签发当前 Attempt 的
lease。跨 Turn lease 在新 Attempt 启动并完成 Session checkpoint/branch 校验后、
首次 provider request 前签发，轻量 system prompt 明确披露
`skill_name + digest + activated_skill_use_lease_id`。compaction、fork、branch change、
digest 变化或祖先链断裂立即使 lease 失效，必须重新调用受限 `read`。每个审核冷
Session 没有历史 lease，必须独立读取。每个 Artifact/候选 commit 时 Broker 都要
重新验证 lease 尚有效，不能只信模型参数。

## 6. Agent 工作区工具与阶段 Artifact

### 6.1 `save_stage_artifact`

生成 Agent 可以调用：

```text
save_stage_artifact(kind, content, skill_use_lease_ids)
```

模型只提交阶段类型、自然内容以及本阶段实际使用的一个或多个
`skill_use_lease_ids`，不负责填写 Case、Session、Turn、Step、Skill、
版本、时间或 digest。中间件负责补齐并验证这些元数据，避免模型把注意力转移到
复杂格式。

mountain-song 第一版允许的阶段类型至少包括：

- `reference_analysis`
- `event_card`
- `arc_plan`
- `lyric_draft`
- `repair_notes`

审核可以拥有 `line_findings`、`review_notes` 等独立阶段类型，但不得写入生成
角色目录。模板通过角色 allowlist 声明允许类型。

### 6.2 `read_stage_artifact`

Agent 可以按稳定 `artifact_id` 或当前角色允许的 `kind` 读取 Case 私有阶段
Artifact。读取必须遵守 Case、角色、版本和摘要边界，不接受任意文件路径。

返修 Turn 默认读取已有的 reference analysis、Event、Arc 和当前歌词，只重建
RepairTicket 要求失效的最小上游阶段。

### 6.3 StageArtifact 合同

平台保存的不可变记录至少包含：

- `artifact_id`
- `case_id`
- `role`
- `session_id`
- `turn_id`
- `attempt_id`
- `model_step_index`
- `content_version`
- `template_id/template_version/template_digest`
- `platform_runtime_contract_version/platform_runtime_contract_digest`
- `source_skill_use_lease_ids`
- `source_skill_load_receipt_ids`
- `source_skill_names/source_skill_digests`（由 lease/receipt 反查，模型不可填写）
- `compaction_generation`
- `source_attempt_state_at_write`
- `kind`
- `content`
- `content_digest`
- `created_at`
- `supersedes_artifact_id`（可选）

StageArtifact 是 Agent 工作区证据，不是权威 `LyricArtifact`、`ReviewArtifact` 或
`SupervisorDecision`。保存它不得创建内容版本、改变路由、触发门禁或交付。

同一 `role + kind + content_version` 可以存在多个不可变 Artifact。每次
`save_stage_artifact` 的 durable transaction 必须同时追加唯一
`StageArtifactActivated` 事件。Attempt 创建时，Broker 在 Case 锁内为每个可写 key
冻结 `baseline_active_artifact_id + activation_state_version`：

- 本 Attempt 第一次保存必须以 baseline 为 `supersedes_artifact_id`；
- 后续保存必须指向本 Attempt 前一个 activated Artifact；
- winner compare-and-set 同时验证 baseline activation state version 未变化；
  已变化则该 Attempt superseded/retry，不能合并两个分支。

读取 active Artifact 时，必须 join 所有 winning Attempt ledger，并选择 activation
chain 中没有被后续 eligible activation supersede 的唯一叶子。failed/superseded
Attempt 的边不参与 eligible chain。Artifact 本体不回写 active 状态；缺失
activation、多个叶子、环、跨版本 supersede 或 baseline 版本冲突一律 fail closed。

### 6.4 歌词候选

生成 Agent 的最终 16 行必须通过：

```text
submit_lyric_candidate(lines[16], skill_use_lease_ids)
```

保存为 `LyricCandidateArtifact`。它记录与 StageArtifact 相同的 Case、Attempt、
版本、模板、运行合同和 durable receipt 元数据，并额外记录 canonical 16 行、
`source_role=generator` 和 content digest。该工具不创建内容版本、不运行门禁、
不路由。总控只能引用候选 `artifact_id + content_digest` 提议
`accept_generated_lyric`；不得复制、补字或重写歌词。v2 不允许总控创作歌词，
需要改动时必须路由回生成 Agent。

### 6.5 平台 Broker、唯一写入者与幂等

extension 只持有由 Orchestrator 为当前 Attempt 注入的不可伪造 capability 和
Broker IPC handle，不持有 Case 数据目录写权限。所有 stateful tool 必须调用
Orchestrator-owned capability broker；Broker 是 Case Artifact、proposal 和
receipt 的唯一 writer。

幂等键固定为 `(case_id, turn_id, attempt_id, tool_call_id)`。durable transaction
顺序固定为：

1. 写 artifact temp 并 fsync；
2. 原子 rename artifact 并 fsync artifact parent；
3. append `prepared` journal record 并 fsync；
4. 最后 append 唯一 `durable_receipt_committed` marker 并 fsync journal；
5. 只有第 4 步完成后才向 extension 返回成功。

并且：

- 同键、相同 canonical payload 返回同一 receipt；
- 同键、不同 payload 返回 `idempotency_conflict`；
- capability 与当前 PID、Attempt、角色、deadline 或允许工具不一致时拒绝；
- extension 崩溃或 IPC 断开时不得留下 eligible 半成品，恢复只认 durable receipt。
- crash recovery 将没有 `durable_receipt_committed` marker 的 artifact 和
  `prepared` event 隔离为 audit-only；不得因为文件已存在而补发 receipt。

Artifact 不回写未来状态。它只记录 `source_attempt_id` 和写入时状态快照；Attempt
是否 terminal/winning 由追加式 `AttemptTerminal` 和 `AttemptWinnerSelected`
ledger 记录决定，资格判断必须 join 当前 ledger。

### 6.6 工具权限

| 角色 | 工具 |
|---|---|
| 总控 | 受限 `read`、`propose_supervisor_action` |
| 生成 | 受限 `read`、`save_stage_artifact`、`read_stage_artifact`、`submit_lyric_candidate` |
| 审核 | 受限 `read`、`save_stage_artifact`、`read_stage_artifact`，仅限审核工作区类型 |

不得向歌词 Agent 开放 Bash、编辑、写文件、任意 read 或直接状态变更工具。
平台工具集合由 Git 固定；模板的 `skill-policy.json` 只能删减本表能力。

## 7. 模板 Skill 目录合同

角色级单一大 Skill 改为独立 Skill 目录和选择策略：

```text
versions/<version>/
├── skill-policy.json
├── skills/
│   ├── generator/
│   │   ├── shan-song-analysis-generate/SKILL.md
│   │   ├── shan-song-event/SKILL.md
│   │   ├── shan-song-arc/SKILL.md
│   │   ├── shan-song-compose/SKILL.md
│   │   └── shan-song-line-revise/SKILL.md
│   └── reviewer/
│       └── shan-song-unity-review/SKILL.md
└── ...
```

每个 Skill 必须有合法 frontmatter：

```yaml
---
name: shan-song-event
description: 构建单一具体演唱事件。初次生成或 Event 被判定需要重建时使用。
---
```

`description` 必须同时说明“做什么”和“何时使用”。缺失 Description、名称冲突、
重复来源或摘要不一致时，模板版本不能激活。

### 7.1 `skill-policy.json`

策略至少声明：

- 每个角色的可用 Skill 名称；
- `workflow_order`；
- 每个 Skill 的 `use_when`；
- 各生产阶段允许选择的 Skill；
- 接受 artifact 前要求出现的加载证据；
- 每个阶段要求或允许的 StageArtifact 类型；
- 各角色允许的工具；
- 各角色 Agent Loop 默认预算；
- 可读取的 references 相对路径；
- 单 Turn 加载数量和字节上限。

策略只限制能力边界和顺序，不把 Skill 正文重新复制到 Prompt。

### 7.2 版本迁移

`versions/v1/` 不可原地修改。mountain-song 的渐进式 Skill 目录必须发布为新模板
版本，例如 `mountain-song/v2`：

1. 从原始 source Skill 复制并校验每个独立 Skill；
2. 删除角色聚合 Skill 中嵌入的重复正文；
3. 建立 `skill-policy.json`；
4. 创建新的 template digest；
5. 运行自动化和真实 Pi evaluation；
6. 验收通过后再激活。

既有 v1 Case 继续绑定原运行包，不被静默迁移。

## 8. 生成 Agent 的选择顺序

初始系统提示只给出以下生产顺序和目录，不放入 Skill 正文：

```text
输入对标分析
  → 事件/场景构建
  → 起承转合结构规划
  → 完整歌词生成
  → 按需定点返修
```

mountain-song 推荐 Skill 映射：

| 阶段 | Skill | 使用条件 |
|---|---|---|
| 输入对标分析 | `shan-song-analysis-generate` | 初次生成，提取对标证据和生产约束 |
| 事件/场景构建 | `shan-song-event` | 初次生成或 Event 重建 |
| 结构规划 | `shan-song-arc` | 初次生成、Arc 重建或 Event 重建 |
| 歌词生成 | `shan-song-compose` | 初次生成或任何影响完整歌词的上游重建 |
| 定点返修 | `shan-song-line-revise` | 存在合法 local RepairTicket 时 |

初次完整生成必须按前四个阶段顺序加载并使用。Agent 可以在执行到对应阶段时才加载
正文，不得在 Turn 开始前一次性加载全部 Skill。各阶段完成后分别保存
`reference_analysis`、`event_card`、`arc_plan` 和至少一个 `lyric_draft`；代码只
检查真实工具事件、来源和存在性，不评价内容质量。

返修阶段按 RepairTicket 选择最小 Skill 集：

- `local_line`：只要求 `shan-song-line-revise`；
- `stanza_rewrite`：加载 `shan-song-compose`，必要时加载 line-revise；
- `arc_rebuild`：按 `shan-song-arc → shan-song-compose`；
- `event_rebuild`：按 `shan-song-event → shan-song-arc → shan-song-compose`；
- `full_regeneration`：重新执行初次生成链。

Agent 可以基于 Description 选择额外的同角色 Skill，但必须解释选择原因，且不能
越过角色 allowlist 或违反顺序。代码不根据歌词语义替 Agent 选择 Skill。

## 9. 审核 Agent 的选择规则

每个歌词版本的新审核 Session 只披露审核角色的 Skill 目录。mountain-song v2
至少包含 `shan-song-unity-review`。

审核 Agent 必须在开始冷审后按需加载该 Skill。审核 Skill 正文不能提前注入
system prompt，也不能从上一个审核 Session 复用。生成角色 Skill 不向审核
Agent 披露。

审核 Turn 内可以包含多个模型 Step，例如加载审核 Skill、读取当前歌词、形成逐行
检查工作区和输出最终审核原文。无论包含多少 Step，一个歌词版本仍只有一个可提交
的终态 `ReviewArtifact`。

审核完成原文仍按
`2026-07-30-supervisor-semantic-adjudication-design.md` 返回总控，不因 Skill
加载机制重新引入 `ReviewResult` 格式要求。

## 10. Session、重复加载与 Agent Loop 预算

- 生成 Agent 使用 Case 持久 Session；已经加载的同摘要 Skill 可以在后续 Turn
  复用。
- 系统提示每轮可以重复披露轻量目录，但不得重复内联正文。
- Agent 在上下文压缩、明确遗忘或需要核对版本时可以重新加载；Loader 记录为
  `skill_reloaded`，不能把合理重载当错误。
- 同一 Session 内 Skill 摘要不可变化；变化立即 quarantine。
- 审核 Session 每个歌词版本全新创建，因此必须独立产生审核 Skill 加载证据。
- 总控的 Skill 采用同一机制，但只披露平台治理 Skill，不披露模板生成或审核
  Skill。

### 10.1 默认硬上限

预算单位是 BusinessTurn，不是 Attempt。平台在 BusinessTurn 创建时持久化
`started_at`、单调时钟基准、`absolute_deadline`、各累计计数器和已消费 receipt；
provider retry、进程恢复和人工 retry 都沿用原预算。平台初始上限如下；模板可以
向下收紧，不能提高：

| 角色 | BusinessTurn 模型 Step | BusinessTurn 工具调用 | 累计墙钟时间 |
|---|---:|---:|---:|
| 总控 | 6 | 8 | 480 秒 |
| 生成 | 12 | 16 | 480 秒 |
| 审核 | 8 | 10 | 480 秒 |

另外：

- 同一工具使用相同关键参数且没有产生新 Artifact 或新摘要时，最多连续重复 2 次；
- 单 Turn Skill 加载数量和总字节继续受 `skill-policy.json` 限制；
- 累计 Token 上限由 Case 创建时冻结的 `model_policy` 给出，必须是正整数且不得
  超过平台对该 provider/model 的硬上限；
- Token 统一按 provider usage 的
  `input_tokens + output_tokens + cache_read_tokens + cache_write_tokens`
  累计；同一 provider 响应只计一次。若工具内部另有模型调用，必须带独立、可验证
  usage receipt 后追加，不能把同一 usage 双计；
- 已产生 assistant message 但缺失或非法 usage 时，该 Attempt 标记 incomplete，
  不得把未知值当 0；
- 每次 provider 请求前、每次工具调用前和 Broker commit 前都重查剩余预算与
  `absolute_deadline`；独立 watchdog 到期立即撤销 Attempt capability；
- 对允许并行的 sibling reference `read`，Broker 必须在 BusinessTurn 锁内按
  assistant source order 原子预留 tool count、read count 和每次声明的最大读取
  bytes；任一预留不能满足时整批拒绝。完成后按实际 bytes 结算，但失败/取消调用
  至少消费一次 tool/read count，且不得通过重试反复获得免费额度；
- 模型 Step、工具调用、Token、墙钟任一达到上限都停止当前 Attempt，且后续 retry
  不获得新额度；
- 预算耗尽的 Turn 标记 `incomplete`，不得形成可流转的完成输出；
- 超预算路径只允许写入 termination receipt 和审计事件，不得提交歌词候选、
  Supervisor action proposal 或任何业务状态；
- 合理的 Skill 重载计入预算并写明原因；
- thinking delta 数量不计入模型 Step，也不得用来证明多模型循环。

“有进展”只按确定性事实判断：新 StageArtifact、新 Skill digest、新工具结果摘要
或终态输出。代码不评价思考内容是否有进展。

## 11. Journal、证据与 UI

Journal 至少记录：

- `agent_turn_started`
- `model_step_started`
- `model_step_completed`
- `tool_call_started`
- `tool_call_completed`
- `skill_catalog_exposed`
- `skill_load_requested`
- `skill_loaded`
- `skill_load_rejected`
- `skill_reloaded`
- `skill_sequence_validated`
- `stage_artifact_saved`
- `stage_artifact_read`
- `agent_turn_completed`
- `agent_loop_budget_exhausted`
- `pi_agent_settled_raw`
- `agent_settled_observed`
- `attempt_winner_selected`
- `attempt_superseded`
- `stage_artifact_activated`
- `durable_receipt_issued`
- `skill_use_lease_pending`
- `skill_use_lease_activated`
- `attempt_evidence_sealed`
- `dispatch_command_committed`
- `dispatch_effect_committed`
- `dispatch_command_acked`
- `dispatch_command_obsoleted`
- `dispatch_command_rejected`

每条成功加载事件至少关联：

- Case、角色、Session、Turn 和 Attempt；
- Skill 名称、模板版本和 digest；
- 加载序号；
- 是否首次加载；
- 不含正文的安全摘要。

每个模型 Step 和工具 Step 必须关联相同的 Case、Session、Turn、Attempt，并带有
单调递增的 `step_index`。Journal 能重建真实“模型 → 工具 → 模型”因果顺序。
每个流式事件记录稳定的 `attempt_transcript_id + raw_event_seq`，并关联 PID、Pi
`turnIndex`、`toolCallId`（适用时）和 durable receipt。Attempt settled 后，
Orchestrator 将该 Attempt 的原始 Pi JSONL 封存为不可变 Case 证据文件，再记录
digest、字节数、event count 和 terminal checkpoint。

持续复用的 Session 文件不能用会变化的全文件 digest 作为早期 Turn 证据。
Session checkpoint 编码固定为：

- `session_file_id`：Case 创建时为该私有 Session 文件分配的不可变 UUID；
- `leaf_entry_id`：Pi Session JSONL 当前叶子 entry 的原生 `id`；
- `branch_fingerprint_version=pi-parent-chain-sha256-v1`；
- `branch_fingerprint`：从 root 到 `leaf_entry_id` 沿原生 `parentId` 得到的有序
  entry-ID 序列，以 UTF-8 `id + "\\n"` 拼接后计算 SHA-256；Pi 没有原生
  `branch_id`，不得自行读取不存在字段；
- `attempt_first_entry_id/attempt_last_entry_id`：严格位于本 Attempt byte range
  内新增完整 JSONL entries 的首末 entry ID；
- `byte_start`：本 Attempt 启动前最后一个完整 `\n` 后的 end-exclusive 文件偏移；
- `byte_end_exclusive`：本 Attempt 退出后最后一个完整 `\n` 后的文件偏移；
- `attempt_entry_count`：严格等于
  `[byte_start, byte_end_exclusive)` 中新增的完整 JSONL entry 数；
- `prefix_sha256`：对原始文件字节 `[0, byte_end_exclusive)` 直接计算 SHA-256，
  不重排 JSON、不规范化换行；
- `last_complete_newline=true`。

checkpoint 只能在 Pi 进程退出、文件句柄关闭、末行以 `\n` 完整结束、所有 JSONL
行可解析并确认 `leaf_entry_id` 后创建并 durable commit。后续文件只能 append；
验证时重读同一 `session_file_id` 的相同 prefix bytes。若文件被截断、前缀变化、
parent ancestry/fingerprint/leaf 不匹配，entry-ID range 与 byte range 不一致，
或存在末尾半行，fail closed。最终 attestation 将流式事件引用
解析到已封存的 Attempt transcript 和该 Attempt 专属 Session prefix checkpoint；
Turn 级证据只引用 winning Attempt checkpoint，不另行复用 entry range。每个 Attempt
启动前都必须重新计算 Pi executable 和平台 extension digest 并与 Case 冻结值
相等。UI 派生 journal、截图或 mock 不能替代这些原始 checkpoint。

Case 页面后续展示两层信息：

1. 模板声明的 Skill 顺序；
2. 当前 Case 实际加载时间线。

Agent 卡片显示“本轮可用 Skill”“本轮实际加载”“来自哪个模板版本”，默认不展示
Skill 正文。卡片内部增加默认折叠的 Step 时间线，展示模型调用、工具调用、阶段
Artifact 和最终输出；证据抽屉允许查看脱敏后的目录和加载事件。

## 12. 与总控语义裁决的关系

Skill Loader 只提供知识和流程指令，不拥有业务路由权：

- 生成 Agent 加载 Skill 后仍把自然输出返回总控；
- 审核 Agent 加载 Skill 后仍把完整审核原文返回总控；
- Skill 正文不能直接调用下一 Agent 或触发交付；
- StageArtifact 不能直接成为权威歌词版本或审核结论；
- 总控通过窄动作合同决定下一跳；
- 代码通过阶段、Skill 加载证据、版本和硬门行使否决权。

`accept_generated_lyric` 提案提交前，代码只校验当前任务类型要求的 Skill 加载
顺序是否有真实 receipt、必需阶段 Artifact 是否存在、候选歌词是否来自同一
winning Attempt，以及 Agent Loop 是否满足可信 `agent_settled_observed` 与
`AttemptEvidenceSealed` 联合谓词；不判断歌词
是否“看起来像使用了 Skill”。生成 Agent 的最终自然输出仍完整返回总控，只有
Orchestrator 接受总控动作提案后能把被引用候选升级为权威 `LyricArtifact`。
主观内容质量仍由审核和总控负责。

## 13. 失败处理

以下情况不得继续创建歌词 artifact、送审或交付：

- Skill Loader 工具不可用；
- Agent 请求未知或非本角色 Skill；
- Skill 路径未精确命中披露的 canonical absolute allowlist、路径逃逸或文件摘要
  不匹配；
- 必须阶段缺少真实 `skill_loaded` 事件；
- 初次生成的加载顺序与模板策略冲突；
- Loader 返回 partial、超限、非 UTF-8 或不完整正文；
- 新审核 Session 没有独立加载审核 Skill；
- system prompt 意外包含完整 Skill 正文；
- Agent Loop 预算耗尽；
- 未收到可信 `agent_settled_observed` / `AttemptEvidenceSealed`，或仅收到 raw
  `agent_end` / `pi_agent_settled_raw`；
- 生成/审核自然输出 Turn 的最后 assistant `stopReason` 非 `stop`，或 stateful
  tool result 后没有后续模型 Step；
- 总控 proposal Turn 不满足
  `stopReason=toolUse + 唯一 propose_supervisor_action + 唯一成功
  terminate=true result + 无 LLM follow-up`；
- 任何 Turn 仍有 pending tool/retry/compaction/continuation；
- 同一工具无进展重复超过上限；
- 必需阶段 Artifact 缺失、来源错误或摘要不匹配；
- Artifact 或歌词候选来自非 winning、failed、cancelled、orphaned 或
  superseded Attempt；
- receipt/lease 缺失、非 durable、幂等冲突或 Skill lease 不能反查；
- 只有 thinking delta，没有第二个实际 assistant `message_start`，却声称发生了
  多次模型调用。

技术加载故障进入 `waiting_human`；Case 快照或摘要损坏进入 `quarantined`。系统
不得用全量内联正文、编排器外部串联多个单次调用或丢弃中间 Step 作为自动降级
策略。

## 14. 验收场景

### 14.1 自动化机制测试

1. system prompt 只包含 Skill 名称、Description、顺序和 Case 私有标识，不包含
   Skill 正文 sentinel。
2. Pi 命令关闭全局 Skill 发现和内置工具，只显式注册当前 Case、当前角色 Skill。
3. 单个 Pi 进程和同一 Session 内出现至少两个真实模型 Step，中间有成功工具调用
   和工具结果。
4. thinking delta 很多但只有一个 `message_start` 时，模型 Step 计数仍为 1。
5. Agent 能按 Pi 原生 catalog 披露的 exact canonical absolute path，通过平台
   覆盖的受限 `read` 在同一事务获得完整 Skill、`SkillLoadReceipt` 和 pending
   `SkillUseLease`；只有成功 tool result 已进入 Session 并形成 activation 后，
   后续模型 Step 才能用该 lease 保存 Artifact。未披露绝对路径、相对路径和目录
   枚举全部拒绝。
6. Agent 能保存和读取 Case 私有 StageArtifact，系统自动补齐来源元数据。
7. 未知 Skill、其他角色 Skill、其他 Case 路径、`..` 和 symlink 全部被拒绝。
8. 初次生成按 analysis → event → arc → compose 产生加载事件，并保存四类必需
   阶段 Artifact。
9. local RepairTicket 的下一 Turn 只要求 line-revise，不重复强制加载四个初始
   Skill。
10. arc/event/full repair 分别遵守对应最小加载链。
11. 每个审核版本的新 Session 都有独立 unity-review 加载事件和多个真实模型
    Step。
12. 缺少有效 SkillUseLease 或必需 StageArtifact 时，
    `accept_generated_lyric` 提案或审核完成
    流转被拒绝。
13. Skill 摘要在 Session 中变化时 Case quarantine。
14. 达到模型、工具、无进展或墙钟预算时 Turn incomplete，且不产生路由副作用。
15. StageArtifact 不能直接创建歌词版本、审核结论或 delivery。
16. sibling stateful tools、动作提案与其他 sibling tool 同批调用均全部拒绝。
17. 同一幂等键同 payload 返回相同 receipt，异 payload 冲突；断电恢复不暴露
    未 durable 的 Artifact。
18. `agent_end` 后发生 retry/compaction 时 Turn 不提前 completed；只有
    可信 `agent_settled_observed + AttemptEvidenceSealed` 联合谓词可选 winning
    Attempt。
19. provider retry、重启和人工 retry 共享 BusinessTurn 累计预算；缺失 usage
    fail closed。
20. 失败 Attempt 的 StageArtifact、歌词候选和动作提案不能流转。
21. 同 Session 同 branch 且 compaction generation 未变时可由历史
    SkillLoadReceipt 签发当前 Attempt lease；compaction/fork/branch change 后
    旧 lease 失效并强制重读。
22. crash 发生在 artifact rename 与 receipt commit 之间时，没有 commit marker
    的文件只进入 audit quarantine。
23. 早期 Turn 的 Session prefix checkpoint 在后续 Session 追加后仍可验证。
24. 只有平台 extension handler 经 capability 提交的
    `agent_settled_observed(ctx_is_idle=true)` durable record 可满足 settled
    条件；伪造 `pi_agent_settled_raw`、仅有 `agent_end` 或仅有 exit 0 均失败。
25. 同 key 连续保存两个 StageArtifact 时产生追加式 activation chain，读取只取
    winning Attempt 的唯一末端；缺 activation 或多叶歧义 fail closed。
26. Session checkpoint 固定使用原始 UTF-8 prefix bytes 和 end-exclusive 偏移；
    后续追加仍可验，截断、改写、半行或 ancestry/leaf 漂移均失败。
27. settled handler 不引用未来 checkpoint；只有进程退出后创建的
    `AttemptEvidenceSealed` 能把 settled receipt、transcript/session checkpoint
    和 exit code 绑定后参与 winner CAS。
28. 新 Turn 首次 StageArtifact 指向 Attempt 启动时冻结的 baseline active；
    baseline state version 并发变化时 winner CAS 失败。
29. 两个 sibling reference read 竞争最后预算时先原子预留，不能共同突破 tool、
    read 或 byte 上限；多个 sibling `SKILL.md` read 被拒绝。
30. 使用真实 Pi Session fixture 验证 fork、parentId 分支和 compaction 后的
    parent-chain fingerprint、byte range 与 lease 失效。
31. `tool_result`/`message_end` hook 已触发但 Session toolResult entry 尚不存在时
    pending Lease 不激活；只在 turn_end 或下一 before-provider-request 查到持久化
    entry 并取得 Broker ACK 后激活。
32. `AttemptEvidenceSealed` 同 payload 重放返回同 receipt，异 payload
    quarantine；缺少独立 commit marker 不能参与 winner CAS。
33. provider retry 的每个 Attempt checkpoint 只含其自身 byte range 与
    `attempt_*_entry` 字段，Turn 只引用 winning Attempt。
34. activation ACK 丢失后同 payload 重试返回原 activated Lease/receipt；异
    payload quarantine；缺 `skill_use_lease_activated_committed` marker 时下一
    provider request 和 Artifact commit 均拒绝。
35. activation 记录的 toolResult entry 与 load entry 均位于当前 leaf 的 parent
    祖先链；正常追加消息仍有效，fork 到不含该 entry 的 leaf 时 lease 失效。

### 14.2 真实 Pi 验收

至少运行：

- 一个 mountain-song v2 正常真实生成 Case；
- 一次真实 local 定点返修；
- 一次新的审核 Session 冷审；
- 一个诱导 Agent 加载未授权 Skill 的负控 Case。
- 一个诱导 Agent 重复调用同一工具直到预算阻断的负控 Case。

报告直接展示：

- 脱敏后的初始 system prompt Skill 目录；
- 单个 Agent Turn 内每次真实模型调用及其 `step_index`；
- 每次真实 Pi Skill 工具调用；
- 对标分析、Event、Arc、中间草稿等 StageArtifact；
- 实际加载顺序、Session、Turn 和 digest；
- 证明 system prompt 未包含完整 Skill 正文的检查结果；
- 初次生成与返修 Turn 的加载集合差异；
- Agent Loop 预算使用量与终止原因；
- 每 Attempt 重新验证的 Pi executable/extension digest、封存的原始 transcript
  digest、Session prefix checkpoint、PID、Attempt、`turnIndex`、`toolCallId`
  和 durable receipt；
- 完整歌词、审核原文、总控裁决和最终状态；
- 未解决问题。

正常 Case 必须证明：同一个生成 Turn、Attempt、Session 内至少发生两次真实模型
Step，且中间存在成功工具调用；多条 thinking delta 不满足该条件。

## 15. 实施顺序与 Git 回滚点

1. Spec：冻结披露、Agent Loop、阶段 Artifact、预算和验收合同。
2. Step 事件层：模型、工具、Attempt 和 terminal boundary 解析。
3. 模板 Schema：`skill-policy.json`、frontmatter、阶段 Artifact 和预算校验。
4. Case bundle：独立 Skill 复制、摘要和角色 allowlist。
5. 平台 extension 与 Broker：受限 `read`、Artifact/歌词候选工具、不可伪造
   capability、唯一写入、幂等和 durability。
6. Pi adapter：显式 Skill 目录、关闭全局发现、启用受限工具和真实 Agent Loop。
7. Journal：Step、目录披露、加载、Artifact、拒绝、预算和顺序事件。
8. Orchestrator：完成输出前的加载、Artifact、预算与 terminal 校验。
9. mountain-song v2：拆分原始 Skill，禁止原地修改 v1。
10. UI：声明链、实际加载时间线和 Turn 内 Step 时间线。
11. 自动化机制测试。
12. 真实 Pi 正常、返修、冷审、未授权和预算负控验收。

每一步独立提交。只有同一 Turn 内真实多模型 Step、真实 Pi 工具调用、阶段
Artifact、Case Journal 和输出证据同时成立时，才可称为 Agent Loop 与渐进式
Skill 披露完成。
