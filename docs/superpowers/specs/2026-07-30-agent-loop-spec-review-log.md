# Agent Loop Spec 对抗审查记录

开始时间：2026-07-30（Asia/Shanghai）  
审查对象：提交 `248237e` 的 Agent Loop、Skill 渐进披露、总控裁决与主运行合同  
最大轮数：5  
审查角色：独立只读子 Agent；主 Agent 负责核验、修订和最终裁决

## Round 1 — 独立审查 Agent

结论：发现 10 个实施阻断。

### 1. P0：总控动作可能提前产生互斥副作用

Pi 0.81.1 默认并行执行同一 assistant message 的 sibling tool calls。现有 Spec
把 `deliver`、返修和送审定义为直接执行动作，却又要求多 Step 不提前产生路由
副作用。总控可能在同一批次调用互斥动作。

修复建议：所有业务动作改为唯一的终止型
`propose_supervisor_action(action, args, decision_nonce)`。工具只持久化提案，不改变
状态。只有在 `agent_settled`、唯一动作、无 sibling 动作和无未决工具后，编排器才
原子校验并提交。

### 2. P0：Case 私有 extension 所有权可能让模板获得任意代码执行

Pi extension 是可执行 TypeScript。现有 `<case-private-extension>` 与模板工具
allowlist 边界含糊，可能让模板或 Case bundle 提供可执行代码。

修复建议：extension 必须由平台拥有、Git 固定、位于模板/Case bundle 外，摘要进入
`platform_runtime_contract_digest`。模板只能从平台 allowlist 中删减工具。

### 3. P0：StageArtifact 缺少单写入、原子落盘、幂等和 durable receipt

Pi sibling 工具默认并行；Node extension 若直接写 Case 文件会与 Python Journal
writer 竞争。崩溃可能出现工具已向模型返回成功但 artifact 未持久化，重试还会
重复保存。

修复建议：extension 只通过 Orchestrator capability broker/IPC 调用唯一 Case
writer。用 `(case_id, turn_id, attempt_id, tool_call_id)` 做幂等键；同键同 payload
返回原 receipt，不同 payload 报冲突。持久化和 fsync 完成后才返回成功。

### 4. P0：失败 Attempt Artifact 的资格与恢复语义缺失

第一次 Attempt 失败前可能已经保存 Artifact，第二次 Attempt 又生成新 Artifact。
当前仅检查 Artifact 存在，失败 Attempt 可能错误满足流转前置条件。

修复建议：Artifact 增加内容版本、模板/运行合同摘要和 Attempt 状态；只有当前 Turn
唯一 winning completed Attempt 的 Artifact 有资格流转。恢复沿用原 Turn 累计预算
和幂等表。

### 5. P0：Pi terminal 定义过早

Pi 的 `agent_end` 后仍可能发生自动重试、压缩重试或 queued continuation。真正静止
边界是 `agent_settled`；现有实现却在 `agent_end` 设置 terminal。

修复建议：completed 联合条件固定为进程退出码 0、收到 `agent_settled`、最后 Pi
turn 的 assistant `stopReason=stop`、无 pending tool、无 retry/compaction、预算
未耗尽。`agent_end` 仅作为生命周期事件。

### 6. P0：总控重新提交 16 行无法证明歌词来自生成 Agent

`accept_generated_lyric(lines[16])` 允许总控复制、漏字或重写，代码又禁止解析生成
自然原文，因此 `source_generator_turn_id` 的来源证明失真。

修复建议：生成 Agent 使用无路由权的 `submit_lyric_candidate` 保存规范候选；总控
只引用 `candidate_artifact_id + content_digest`。若总控改词，必须另存总控来源的新
内容 Artifact。

### 7. P0：Pi 原生 Skill 协议与自定义 Loader 未选定

Pi 原生 `--skill` 目录提示模型使用 `read` 加载 `SKILL.md`，现有 Spec 同时禁用
built-in `read`，又允许实现自行选择受限 `read` 或 `load_skill`，无法形成稳定
合同和一致测试。

修复建议：必须二选一。建议保留 Pi 原生 `--skill`，由平台 extension 注册受限
`read` 覆盖，只允许目录披露的精确 Skill/reference 路径，并快照测试最终 system
prompt。

### 8. P1：StageArtifact 的 Skill 来源无法自动真实推导

一个模型 Step 可能加载多个 Skill，也可能跨 Turn 复用。中间件无法可靠猜测单一
`source_skill_name`。

修复建议：`load_skill` 返回不可伪造的 `skill_receipt_id`；
`save_stage_artifact` 引用一个或多个 receipt。Artifact 增加模板版本、内容版本和
compaction generation；按 kind 读取时定义唯一 active/supersedes 规则。

### 9. P1：Agent Loop 预算无法可靠执行

现有 Spec 没定义预算是否跨 Attempt/恢复累计、Token 口径、缺失 usage 行为和终止
执行点；当前 480 秒是每个 Attempt，重试可能运行约 960 秒。

修复建议：预算以 BusinessTurn 为单位跨 Attempt、重启和人工 retry 累计，持久化
绝对 deadline。定义 Token 公式，usage 缺失 fail closed；每次 provider request 和
tool call 前检查，外部 watchdog 管墙钟。

### 10. P1：权威优先级与根 PLAN 冲突

用户指定根 `PLAN.md` 为最高优先级，但主 Spec 优先级未包含根 PLAN，新增 Stage、
多 Step UI 和 v2 迁移也未说明属于原 Lite 还是新 Epic。

修复建议：在根 PLAN 增加 dated amendment，明确新 Spec 覆盖条款、阶段归属和发布
名词；保留 P0a/P0b 历史，不改写此前 Lite 完成事实。审查通过前主 Spec 状态改为
`Review Required`。

### 补充验收要求

真实验收必须保存 Pi 可执行文件版本/摘要、原始 JSONL transcript 摘要、Session
JSONL 摘要、PID/Attempt、Pi `turnIndex`、`toolCallId` 和 durable receipt。UI 派生
Journal 或 mock runner 事件不能作为真实多模型 Step 证据。

VERDICT: REVISE

### 主 Agent 的处理决定

10 项均接受。它们都属于合同缺口，不是实现偏好。Round 2 前将：

1. 引入只提案、不执行的唯一终止型总控动作与原子提交边界；
2. 固定平台 extension 所有权和 capability broker；
3. 补齐 Artifact 幂等、原子持久化、winning Attempt 和恢复资格；
4. 以 `agent_settled` 定义终态；
5. 用生成候选 Artifact 取代总控复制歌词；
6. 选定 Pi 原生 `--skill` + 平台受限 `read`；
7. 用 Skill receipt 建立多来源 provenance；
8. 把所有预算改为 BusinessTurn 累计；
9. 增加根 PLAN dated amendment 与发布名词边界；
10. 增加不可伪造的真实 Pi 原始证据合同。

### Round 1 修订结果

已按上述 10 项完成 Spec 修订：

1. 根 `PLAN.md` 增加 dated amendment，明确 Agent Loop v2 是独立 Epic、权威顺序、
   历史 P0a/P0b/P1 边界和发布名词。
2. 总控只保留 terminating `propose_supervisor_action`；proposal durable 后仍无
   副作用，必须等待 `agent_settled` 联合谓词再由 Orchestrator 原子提交。
3. 平台 extension 改为 Git 固定的 `platform_extensions/case_agent_tools.ts`，
   位于模板和 Case bundle 之外；模板只能删减平台工具集合。
4. extension 仅持有不可伪造 Attempt capability，通过 Orchestrator-owned Broker
   写入；Broker 是唯一 writer，并定义幂等键、同键冲突和 fsync/rename durable
   receipt。
5. 增加 winning Attempt、failed Attempt audit-only、BusinessTurn 跨 Attempt
   恢复合同。
6. 终态固定为 exit 0 + `agent_settled` + 最后 assistant
   `stopReason=stop` + 无 pending/retry/compaction + 预算有效；`agent_end` 仅为
   lifecycle。
7. 生成 Agent 使用 `submit_lyric_candidate`，总控只引用 candidate ID 与 digest；
   v2 禁止总控改词。
8. Skill loader 唯一选定为覆盖 Pi 内置名的受限 `read`；Skill 和 Artifact 通过
   不可伪造、可多值引用的 `skill_receipt_id` 建立 provenance。
9. Budget 改为 BusinessTurn 级 absolute deadline 和累计模型/工具/Token/墙钟
   预算；定义 Token 公式、缺失 usage fail closed、preflight 和 watchdog。
10. 真实验收增加 Pi executable/extension digest、原始 transcript/session digest、
    PID、Attempt、`turnIndex`、`toolCallId` 和 durable receipt。

修订文件：

- `PLAN.md`
- `STYLE_TEMPLATE_RUNTIME_SPEC.md`
- `2026-07-30-progressive-skill-disclosure-design.md`
- `2026-07-30-supervisor-semantic-adjudication-design.md`

静态检查：`git diff --check` 通过。待同一审查 Agent 执行 Round 2。

## Round 2

审查基线：`c561368`

### 1. P0：terminating proposal 与 `stopReason=stop` 互相排斥

Pi `terminate:true` 会跳过后续 LLM call，最终提案 assistant 的 stop reason 是
`toolUse`，不会再产生 `stop` assistant。旧联合谓词会令所有总控动作永远
incomplete。

修订：终态改成角色化二选一。生成/审核自然输出 Turn 要求
`stopReason=stop`；总控 proposal Turn 要求 `stopReason=toolUse`、唯一提案工具、
唯一成功且 `terminate=true` 的结果、无后续 LLM，并共同等待 `agent_settled`。

### 2. P0：Pi 原生 Skill 绝对路径与只接受相对路径冲突

Pi 0.81.1 原生 catalog 在 `<location>` 中披露 absolute `skill.filePath`，并要求
reference 解析成 absolute path。严格遵循 Pi 提示的模型会被旧 Loader 拒绝。

修订：受限 `read` 只接受真实 system prompt 披露的 exact canonical absolute
Skill path，以及 manifest 确定性派生的 exact reference absolute path；Broker
仍按 Case manifest 字节级 allowlist 和 no-follow 校验，公开界面只显示相对路径。

### 3. P1：跨 Turn Skill 复用与 receipt 绑定范围冲突

旧合同把 receipt 绑定加载 Turn/Attempt，同时又要求后续 Turn 不必重读，缺少复用
资格。

修订：拆为不可变 `SkillLoadReceipt` 与当前 Attempt `SkillUseLease`。Lease 只在
同 Session branch、同 digest、同 compaction generation、祖先链仍含加载结果且
LoadReceipt 来自当前 Attempt 或此前 winning Turn 时签发；compaction/fork/branch
change/digest drift 强制重读。

### 4. P1：不可变 Artifact 包含未来才确定的可变状态

旧 Artifact 的 `attempt_status` 和 Proposal 多态 status 需要事后回写。

修订：Artifact 只保留 `source_attempt_id` 和可选写入时状态；Attempt terminal 和
winner 使用追加式 ledger。Proposal 本体固定 `status=proposed`，接受形成 Decision，
拒绝/失效形成追加事件。

### 5. P1：ReviewArtifact 缺少 winning Attempt 来源

旧字段无法证明审核原文来自哪个 provider Attempt。

修订：增加 `source_reviewer_attempt_id`、runtime/template digest、
`agent_raw_output_id`、transcript checkpoint 和 deterministic commit receipt；
只在 winner CAS 后按固定创建键由 Broker 创建一次。

### 6. P1：durability 缺少最终 commit marker

仅凭 artifact rename 和 journal 写入不能区分崩溃中的 prepared transaction。

修订：固定 temp fsync → rename/parent fsync → prepared journal fsync →
`durable_receipt_committed` marker fsync 的顺序；只有 marker 存在才成功/可见，
其余半成品 audit-only。

### 7. P1：持续 Session 的全文件 digest 会变化

旧合同要求每个流式事件带最终 transcript/session digest，但这些值在事件发生时
尚不可知，Session 后续还会追加。

修订：流式事件只记录 `attempt_transcript_id + raw_event_seq`；settled 后封存
Attempt transcript。Session 记录 entry range 与 prefix digest checkpoint；每个
Attempt 启动前重验 Pi executable/extension digest。

VERDICT: REVISE

### 主 Agent 的处理决定

7 项均接受并已落实到三份 v2 Spec。Round 3 将由同一审查 Agent 复核上述修订是否
可实现，并继续寻找遗漏的权限、恢复和证据问题。

## Round 3

审查基线：`0f45b8d`

### 1. P0：首次加载后没有 `SkillUseLease`

`read` 只返回 LoadReceipt，但 Artifact 工具要求 UseLease，首次生成和冷审会无法
保存产物。

修订：首次受限 `read` 在同一 durable transaction 创建并返回
`SkillLoadReceipt + 当前 Attempt SkillUseLease`。跨 Turn lease 在 Attempt 启动后、
首个 provider request 前签发并披露；每次 Artifact commit 重验 lease。

### 2. P0：失败规则仍拒绝合法 terminating proposal

正向谓词已允许 `toolUse + terminate`，旧失败表仍笼统要求 `stop` 和工具后续模型
Step。

修订：失败表按角色分开：生成/审核要求 `stop` 且 stateful tool 后续接；总控要求
唯一 `toolUse + propose_supervisor_action + terminate=true + 无 follow-up`。

### 3. P1：`AgentSettledObserved` 缺少可信记录合同

旧 Journal 名称可能把 raw stdout 与 extension 可信观察混为一谈，也没有幂等键和
durable ACK。

修订：分离 `pi_agent_settled_raw` 与 `agent_settled_observed`；冻结 Case/Turn/
Attempt/Session、PID、extension digest、last turn/message/checkpoint、
`ctx_is_idle`、capability 等字段；固定语义幂等键，handler 必须等待 Broker durable
ACK。

### 4. P1：不可变 StageArtifact 的 active 选择未定义

旧文字要求“显式标记 active”，但没有追加账本。

修订：每次保存同事务追加 `StageArtifactActivated`，Broker 在 Case 锁内填入此前
active 作为 supersedes；读取 join winning ledger，并只选 activation chain 的唯一
叶子，歧义 fail closed。

### 5. P1：Session prefix checkpoint 编码不完整

entry range、digest 输入、branch leaf 和封存时点不明确。

修订：冻结 Session file UUID、branch/leaf entry ID、首末 entry ID、UTF-8 原始
byte start/end-exclusive、entry count、原始 prefix SHA-256 和完整末行标志；仅在
进程退出、句柄关闭、完整 JSONL 可解析后 durable commit。

VERDICT: REVISE

### 主 Agent 的处理决定

5 项均接受并已落实。Round 4 继续由同一审查 Agent 复核；在其 APPROVED 前仍保持
`Review Required`，不进入运行时代码实施。

## Round 4

审查基线：`b76ca6e`

### 1. P0：settled 观察引用未来 checkpoint

settled handler 在进程退出前运行，不能引用只能在退出后创建的 transcript/session
checkpoint。

修订：settled 只记录 last turn/message/raw seq；进程退出并创建两个 checkpoint 后
追加 `AttemptEvidenceSealed`，winning CAS 同时要求 settled receipt 与 sealed
evidence。

### 2. P0：首次 Lease 在 tool result 进入 Session 前不能证明 ancestry

旧合同在 `read` 返回前把 Lease 当有效，但 Pi 此时尚未把 tool result 写入 Session。

修订：`read` 返回 pending Lease；extension 观察成功 tool-result 后追加
`SkillUseLeaseActivated`。Artifact commit 验证
read call → result → 后续 model Step → Artifact call 因果链，退出后再用 Session
checkpoint 终验。

### 3. P1：StageArtifact 跨 Turn baseline 缺失

修订：Attempt 启动冻结 baseline active 与 activation state version；首次保存指向
baseline，后续保存指向本 Attempt 前一节点；winner CAS 检查 baseline version。

### 4. P1：Pi Session 没有原生 `branch_id`

修订：改用 `pi-parent-chain-sha256-v1`：按 parentId 从 root 到 leaf 的 entry ID
序列计算版本化 fingerprint；同时冻结 Attempt 前 byte start、退出后
end-exclusive、entry range 和 ancestry 一致性。

### 5. P1：高优先级文档混用 raw settled 与可信 observed

修订：根 PLAN、主 Spec、渐进式 Spec 和总控 Spec 的完成谓词统一为可信
`agent_settled_observed + AttemptEvidenceSealed`；`agent_settled` 仅表示 Pi hook，
raw 事件固定为 `pi_agent_settled_raw`。主 Spec 同步候选工具 Lease 参数。

### 6. P1：并行 read 预算 TOCTOU

修订：reference sibling read 在 BusinessTurn 锁内按 source order 原子预留 tool/
read/max-byte 预算；实际结算但失败也消费次数。`SKILL.md` read 因创建
receipt/pending Lease，每个 assistant message 只允许一个，有序 Skill 不可 sibling。

VERDICT: REVISE

### 主 Agent 的补充修订

主 Agent 另发现总控 Decision、Case state 与下一 Agent 调度之间存在 crash 窗口。
已增加同事务 `DispatchCommand` outbox、确定性 command ID、commit marker、恢复
重放与下游幂等 ACK 合同，避免重复 Turn/Session/版本/交付。

Round 5 将进行最终对抗复审；通过前仍不实施运行时代码。

## Round 5

审查基线：`ae6b59c`

默认审查轮数上限到此，但用户明确要求“直到没有问题可以实施为止”，因此本轮
REVISE 后继续使用同一审查 Agent 做定向确认，不以轮数替代质量门。

### 1. P0：Lease 激活仍可能早于 Session 持久化

Pi 的 `tool_result` 和 `message_end` hook 都可能早于 Session entry 落盘。

修订：明确禁止在两个 hook 激活；只在 `turn_end` 后通过 sessionManager 查到持久化
成功 toolResult entry，或在下一 `before_provider_request` 阻塞重查后激活，并等待
Broker durable ACK。Artifact commit 验证激活与后续模型 Step 因果链。

### 2. P0：Outbox 未区分动作接受与 effect 完成

修订：Decision 事务只进入 action-specific pending state；Command 固定 source/
pending state version、payload digest 和 effect type。下游 effect 事务重验 pending
state/version 与非取消终态，再创建效果并推进状态。取消/漂移使 command
obsoleted/rejected；effect 成功但 ACK 丢失时幂等返回原 receipt；`delivered` 只能
由 delivery effect 事务产生。

### 3. P1：`AttemptEvidenceSealed` 自身缺幂等 durable 合同

修订：固定语义幂等键、canonical 字段、版本化长度分帧 terminal digest 和独立
`attempt_evidence_sealed_committed` marker；同 payload 重放，异 payload
quarantine；只有完整 marker 能进入 winner CAS。

### 4. P1：Session entry range 混用 Turn/Attempt

修订：字段改为 `attempt_first_entry_id/attempt_last_entry_id/
attempt_entry_count`，严格对应本 Attempt byte range；Turn 只引用 winning
Attempt checkpoint。

### P2 同步修订

`command_id` 改为版本化长度分帧 canonical tuple 的 SHA-256，消除裸字符串拼接
歧义。

VERDICT: REVISE

### 主 Agent 的处理决定

全部接受并已落实。继续同一审查 Agent 的定向复核，直到获得无实施阻断的
`VERDICT: APPROVED`。

## Round 6

审查基线：`8b05ecf`

Round 5 的四个主体阻断已闭合；没有新 P0，剩余两个 P1。

### 1. P1：Lease activation 缺少独立幂等 durable 合同

修订：activation 使用 `(pending_skill_use_lease_id, "activate")` 独立幂等键；
冻结 Case/Turn/Attempt/Session、read call、LoadReceipt、pending Lease、持久化
toolResult entry/toolCallId、raw seq、compaction 和 branch fingerprint payload；
最后写 `skill_use_lease_activated_committed` marker。同 payload 重放，异 payload
quarantine；provider/Artifact 只接受完整 marker。

### 2. P1：pending Case state 与根 PLAN 状态枚举冲突

修订：所有 dispatch pending 值明确为 `workflow_phase/dispatch_phase`，高层 Case
status 保持 `running`，同一 state version 覆盖三者。阶段矩阵新增 pending phase，
禁止新总控动作；冻结每个 effect 转换。`ask_human/request_input_repair` 直接进入
`waiting_human` 且无 outbox。永久拒绝进入 waiting_human，摘要损坏 quarantine，
不得永久 pending。

VERDICT: REVISE

### 主 Agent 的处理决定

两项均接受并已落实，继续同一审查 Agent 定向复核。

## Round 7

审查基线：`636d577`

定向复核确认：

- Lease activation 的独立幂等、canonical payload、commit marker 和 ACK 重放闭合；
- pending 已严格归入 workflow/dispatch phase，高层 Case status 保持 `running`；
- state version、阶段矩阵、effect 转换、取消/漂移/永久拒绝和 delivered 边界闭合；
- 此前 AttemptEvidenceSealed、Session Attempt range、outbox replay、
  StageArtifact baseline、有序 Skill read 等合同未被破坏；
- 未发现新的高优先级冲突、权限绕过或恢复竞态。

非阻断建议已同步：

- Journal/UI 清单补列 Lease activation 和 Dispatch 生命周期事件；
- 增加 activation entry 必须属于当前 leaf 祖先链的测试；
- pending UI 固定显示“动作已接受，等待调度”。

VERDICT: APPROVED

### 最终结论

三份 v2 Spec 可以从 `Review Required` 更新为 `Implementation Ready`。该结论只表示
合同已达到可实施状态，不表示运行时代码、自动化机制测试或真实 Pi Case 已完成。
