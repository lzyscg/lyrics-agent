# Plan Review Log: 风格生产模板运行时

Act 1 (grill) complete — plan locked with the user. MAX_ROUNDS=5.

PLAN_FILE=`docs/superpowers/plans/2026-07-27-style-template-runtime-plan.md`

Reviewer model: `gpt-5.6-sol` from Codex CLI config (unpinned command) —
`codex-cli 0.142.5`.

## Round 1 — Codex

Material flaws remain:

1. Draft lifecycle is impossible: draft versions cannot create Cases, yet activation requires real Pi Cases.
Fix: add a dev-only, non-deliverable draft runner that produces promotion evidence.

2. Young’s draft-only template contradicts the rule that every default version must be active.
Fix: allow draft-only templates to omit `default_version`, or add a separate `development_version`.

3. “Atomic snapshot creation” has no algorithm; current code creates the final Case directory before writes, so failures leave partial Cases.
Fix: build in a sibling temporary directory, validate/hash/fsync everything, then atomically rename and clean up failures.

4. Version immutability is merely asserted and is vulnerable to symlinks, special files, size bombs and scan/copy TOCTOU.
Fix: reject non-regular files and symlinks, impose file-count/byte limits, copy first, validate the copy, and hash a length-framed canonical stream.

5. A Python subprocess is not a security sandbox: standard-library validators can read credentials, open sockets, spawn children and alter Case snapshots.
Fix: use declarative validators or an OS/container sandbox with minimal environment, no network, read-only mounts and CPU/memory/process limits.

6. Snapshot corruption is not truly fail-closed: startup currently silently drops load errors, while any `waiting_human` Case can be manually continued into an Agent.
Fix: introduce a quarantined terminal state, expose invalid Cases, and reject every execution/continue action for `template_snapshot_invalid`.

7. Template-gate routing is undefined for a valid `pass:false`; only crashes and malformed output have a stated destination.
Fix: specify public-gate → template-gate ordering, RepairTicket construction, budget handling, revalidation and a delivery predicate requiring both gates to pass.

8. Gate output consistency is unspecified, so `pass:true` could accompany failed checks or problem lines.
Fix: define cross-field invariants and have platform code recompute the aggregate result rather than trust plugin `pass`.

9. Optional golden lines break current code: empty is rejected, while `golden_line in line` is true for every line when empty.
Fix: represent absence as `None` and add explicit no-golden branches across normalization, validation, prompts and repair scoping.

10. Avoid-term counting is ambiguous for overlapping/nested terms and ties in “minimum lines,” making routing nondeterministic.
Fix: define Unicode normalization, overlapping semantics and a deterministic minimum-line/tie-break algorithm with adversarial fixtures.

11. The “restricted JSON Schema” has no exact draft, keyword subset, `additionalProperties` policy, normalization order or complexity limits.
Fix: publish a platform meta-schema, forbid references/unsafe regex features, cap depth and sizes, and revalidate after canonical normalization.

12. Historical and newly created legacy Cases are indistinguishable because both lack template metadata; “old read-only” will conflict with restartable legacy behavior.
Fix: persist `case_kind` and `creation_schema_version`, treating only missing-version historical Cases as read-only.

13. The claimed historical replay is already incompatible with `_load_existing()`, which loads only ten Cases and silently skips invalid ones.
Fix: implement a durable Case index or validated lazy loading instead of truncating startup discovery.

14. Template snapshotting does not freeze platform prompts, SDK, hard gates or adapters, so resuming after an upgrade can change behavior under the same template digest.
Fix: persist and enforce a platform runtime-contract version/digest, with explicit versioned adapters or refusal to resume incompatibly.

15. Snapshot Skills are not wired to Pi: the runner still hardcodes `LITE_ROOT/skills`, and reviewer calls overwrite their supplied task prompt.
Fix: make `RoleProfile` carry a validated snapshot Skill path and template prompt bundle, then pass both explicitly through `PiStreamRunner`.

16. Activation evidence is ceremonial: registration checks path existence, not whether evidence matches the template digest or demonstrates repair closure; requiring full real inputs in a Git template also risks leaking production material.
Fix: require a machine-readable attestation tied to template digest and Case IDs, with sanitized public evidence and private evidence stored outside Git.

17. The test plan omits the highest-risk cases: concurrent manifest changes, symlink/special-file packages, sandbox escape, double activation, core-version mismatch and manual continuation from quarantine.
Fix: add these tests explicitly before implementation and make promotion tests exercise real failure → routing → repair → fresh review.

VERDICT: REVISE

### Codex primary response

采纳第 1–4、6–17 项，并据此加固设计和实施计划：

- 增加 CLI 专用、不可交付的 `template_evaluation` Case，draft-only 模板允许省略
  默认版本，消除激活生命周期死锁。
- 写明同文件系统临时目录、普通文件/no-follow、数量与字节上限、私有副本校验、
  长度分帧摘要、fsync、原子 rename 和发布后建索引的完整快照算法。
- 增加 `quarantined` 终态、平台运行合同摘要、全量轻量 Case 索引、明确
  `case_kind/creation_schema_version`，禁止人工继续损坏或不兼容 Case。
- 固定公共硬门 → 模板门禁 → 新审核 Session 顺序，定义 RepairTicket、共享返修
  预算、两层重验、联合交付谓词与门禁字段不变量。
- 规定 `golden_line=None` 全链路分支、受限 Schema 精确子集、NFC 规范化、规避词
  重叠/并列算法和对抗 fixture。
- 把 snapshot Skill/Prompt 显式接入 RoleProfile 与 PiStreamRunner；验收改为摘要
  绑定的机器可读 attestation，生产原始物料留在 Git 外。
- 补齐并发源变更、链接/特殊文件、输出/进程限制、重复激活、核心合同不兼容、
  quarantine 禁止 continue 和真实失败→返修→冷审测试。

第 5 项接受“子进程不是安全沙箱”的判断，但不引入当前阶段的容器/网络沙箱。
第一版明确只接收仓库内、经 Git 审查的受信任模板，Worker 的目标是故障隔离；
它使用最小环境、只读模板副本、私有工作目录、资源限制与进程组清理。防恶意模板
是未来开放上传或第三方模板时的独立安全项目，不在当前已确认范围内。

## Round 2 — Codex

Most prior findings are addressed, and the trusted-template/fault-isolation threat model is now coherent. Remaining material issues:

1. Draft evaluation still cannot satisfy the active-template requirement: evaluation Cases forbid `DELIVER`, while activation requires a normal Case that completes delivery.
Fix: define success as `evaluation_complete` with the full production delivery predicate true, then require an optional post-activation delivery smoke test.

2. Case publication still has a crash window because the directory is renamed before its first journal event exists.
Fix: create and fsync `case_created` plus initial state inside the temporary directory before rename; reconcile or quarantine stale temporary directories at startup.

3. Private-copy validation does not explicitly require its digest to equal the active attestation digest, so a valid but unaccepted source revision can pass after startup registration.
Fix: under the publication lock, reread release metadata and require `copied_digest == active_attestation.template_digest` before Case rename.

4. Optional `golden_line=None` conflicts with the Schema subset, which permits only strings; inserting `None` makes the normalized object fail its second validation.
Fix: keep the field absent through Schema validation and map absence to `None` only in the typed runtime object, or explicitly permit JSON null.

5. The new CLI becomes a second Case/index writer, but the design only has in-process manager locking and a template activation lock.
Fix: give evaluation Cases a separate runtime root, or add one process-wide filesystem lock covering Case creation, running-slot allocation and index publication.

6. Atomic activation conflicts with “no hot updates”: a running service can retain stale registry/API state while `template.json` changes underneath it.
Fix: either require offline activation followed by restart, or implement an atomic registry-generation reload shared by activation, listing and Case creation.

7. Gate-worker faults enter `waiting_human`, but allowed recovery actions remain undefined; the current generic continuation endpoint can target any Agent.
Fix: define blocking-code action matrices so gate faults allow only `retry_gate` or cancel, and enforce prerequisite gates again at every reviewer/delivery entry.

8. Runtime-contract mismatch appears to quarantine every restored Case, including already delivered or cancelled evidence that requires no further execution.
Fix: quarantine only resumable Cases; preserve existing terminal status for completed Cases and attach a non-mutating compatibility warning.

9. Attestation validation is still specified mainly as digest matching; the claimed normal/negative outcomes, repair closure and fresh reviewer Session could be fabricated or stale.
Fix: make activation rederive those facts from immutable evaluation journals/private evidence and compare them field-by-field with the attestation.

10. New legacy Cases are promised recoverability, but RoleProfile/Skill resolution is moved to template snapshots that legacy Cases do not possess.
Fix: define and freeze a separate `legacy-v1` runtime bundle per new legacy Case, or explicitly preserve the old resolver and assets as a versioned compatibility path.

VERDICT: REVISE

### Codex primary response

十项全部采纳：

- draft 验收的成功终态定义为 `evaluation_complete`，要求生产交付联合谓词为真，
  只是禁止产生外部交付动作；激活后的真实交付 smoke test 作为可选追加证据。
- `case_created`、初始状态和 ready marker 在临时目录内先写入并 fsync；启动时对
  遗留临时目录做恢复或隔离。复制摘要必须在发布锁内与 active attestation 摘要一致。
- 可选金句在 Schema 校验期间保持字段缺失，转换为 typed runtime object 后才使用
  `None`；draft evaluation 使用独立 runtime root 和索引。
- 激活改为离线命令，服务运行时拒绝修改；激活成功后必须重启服务加载新 registry
  generation。
- 为各 blocking code 定义 allowed-actions matrix；门禁故障只允许 `retry_gate`
  或 cancel，并在 reviewer 与 delivery 入口重新断言前置门禁。
- 只有可恢复 Case 因运行合同不兼容进入 quarantine；已交付/取消 Case 保持终态并
  附加只读兼容性警告。
- 激活从不可变 evaluation journal 和私有证据逐字段重算验收事实；新 legacy Case
  同样冻结独立的 `legacy-v1` 运行包，不走模板快照解析。

## Round 3 — Codex

All ten Round 2 findings are now addressed, including evaluation lifecycle, atomic publication, digest binding, optional gold line, writer isolation, offline activation, action matrices, terminal compatibility, evidence rederivation, and legacy runtime freezing.

Remaining blockers:

1. Recovery may publish a stale `ready_to_publish` directory after an offline activation changed or deactivated that template.
Fix: recovery must reacquire the publication lock and revalidate current active status plus attestation digest before rename.

2. Rename durability is incomplete because the design does not explicitly fsync the Case-root parent after rename.
Fix: fsync the parent directory after Case rename and before index publication, with a crash test for that boundary.

3. Snapshot integrity is checked at creation and recovery, but not during a live multi-turn Case; accidental modification could change a Skill or Prompt before delivery under the old recorded digest.
Fix: make snapshot files read-only and verify their digest before each Agent/gate invocation and final delivery, quarantining on mismatch.

4. Provider failure permits changing a Case’s model and retrying, but supervisor/generator Sessions are persistent and the model configuration is otherwise frozen for reproducibility.
Fix: either forbid model changes and require a new Case, or define a new provenance epoch with fresh affected Sessions and explicit state invalidation.

5. A configured template validator can return `checks: []`; `all([])` then silently passes a broken validator.
Fix: require at least one check whenever a validator entrypoint is configured, reserving “no checks” for templates with no validator.

VERDICT: REVISE

### Codex primary response

五项全部采纳：

- 遗留 ready 目录恢复时重新获取发布锁，并重验当前版本仍 active 且 attestation
  摘要一致；rename 后 fsync Case 根父目录，再发布索引。
- 模板/legacy 快照发布后设为只读；每次 Agent、门禁和最终交付前重算摘要，不一致
  立即 quarantine。
- Case 模型在创建后冻结。provider/model 故障只允许按原配置重试或 cancel；更换
  模型必须创建新 Case，避免持久 Session 与 provenance 被悄然改写。
- 配置模板 validator 时 `checks` 至少一项；只有完全没有 validator 的模板才跳过
  该层，不允许空数组利用 `all([])` 通过。

## Round 4 — Codex

The five Round 3 blockers are addressed. Three state-machine ambiguities remain:

1. Evaluation Cases “disable `DELIVER`” yet require a supervisor delivery decision; the supervisor cannot produce the predicate if that action is forbidden.
Fix: allow `DELIVER` as a decision token in evaluation mode but map it exclusively to `evaluation_complete` with no delivery side effect, or add `EVALUATION_APPROVE`.

2. Ready-directory recovery only defines the active-template/attestation predicate, which does not apply to draft evaluation or legacy Cases.
Fix: define separate recovery predicates for production templates, draft evaluations and `legacy-v1`, each bound to the digest stored in its ready marker.

3. Contract mismatch preserves only delivered/cancelled Cases, leaving existing terminal states such as `failed` ambiguous.
Fix: preserve every terminal state and attach warnings; quarantine only states from which execution could otherwise resume.

VERDICT: REVISE

### Codex primary response

三项全部采纳：

- evaluation 模式允许总控产生 `DELIVER` 决策 token，但状态机只能把它映射为
  `evaluation_complete`，且执行层不存在外部交付副作用。
- ready 恢复分别定义 template production、template evaluation 与 legacy-v1
  谓词，各自校验 marker 中的 bundle/runtime digest。
- 运行合同或快照不兼容时保留 `is_terminal=true` 的任何既有终态并附 warning；
  只有原本可恢复的非终态 Case 才进入 quarantine。

## Round 5 — Codex

All three Round 4 ambiguities are resolved. The plan and design now provide coherent, testable contracts for lifecycle, persistence, recovery, isolation, routing, compatibility, evidence, and rollback. I found no remaining material implementation blockers.

VERDICT: APPROVED

## Resolution

五轮只读对抗审查完成并通过。Codex reviewer thread：
`019fa254-08f1-7470-90fa-f0da54196c11`。

没有写实现代码；下一步必须由用户选择实现方式后再进入 Build。
