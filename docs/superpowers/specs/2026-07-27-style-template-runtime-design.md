# 风格生产模板运行时设计

日期：2026-07-27  
状态：用户已确认，五轮只读对抗审查通过；内容输出、路由、Agent Loop 与 Skill
加载边界已被
`2026-07-30-supervisor-semantic-adjudication-design.md` 和
`2026-07-30-progressive-skill-disclosure-design.md` 修订

> 2026-07-30 修订说明：本文件中“中间件负责生成/审核正文语义提取”、门禁失败
> 或审核返修由代码直接路由等条款，仅保留为历史设计记录。新 Case 必须把生成和
> 审核完整原文返回总控，由总控通过窄动作合同逐轮裁决；代码只执行确定性校验、
> 状态约束和交付否决。
>
> Skill 加载同样以 2026-07-30 修订为准：系统提示只披露当前角色可用 Skill 的
> 名称、Description 和顺序，完整正文由 Agent 从 Case 私有运行包按需加载；本
> 文件中的单一角色 Skill 路径只保留为 v1 历史合同。同一个 Agent Turn 可以在
> 同一 Pi 进程和 Session 内包含多个真实模型/工具 Step，并保存非权威阶段
> Artifact；thinking delta 或多个外部单次调用不得冒充 Agent Loop。

## 1. 目标

把当前固定的山歌生产能力改造成可注册、可版本化、可审计的“风格生产模板”。
创建 Case 时指定模板；模板决定不可覆盖的核心风格、输入字段、生成和审核
Skill、风格 Prompt 以及模板专属门禁。平台继续固定拥有三 Agent 工作流、Session
策略、公共 4×4 硬门、状态机、返修冻结和交付否决权。

第一版迁移现有山歌能力，并新增一个年轻风格模板。第一阶段只交付后端模板
运行时、API、命令行校验工具和真实验收，不进行前端重构。

## 2. 固定系统边界

- 所有模板固定输出 16 行、四段、每段四行。
- 模板不能增加 Agent、删除 Agent、改变路由或改变 Session 策略。
- 总控使用平台通用治理 Skill。
- 生成和审核 Skill 由模板独立提供。
- 总控和生成在 Case 内保持 Session。
- 每个歌词版本使用新的审核 Session。
- 代码继续拥有状态、允许动作、返修范围和最终交付否决权。
- partial、incomplete、ambiguous、非法语义和非法门禁输出不得继续流转。
- 模板之间不允许继承，只能依赖平台公共能力。

## 3. 目录协议

```text
templates/
├── mountain-song/
│   ├── template.json
│   ├── acceptance/
│   │   └── v1/
│   └── versions/
│       └── v1/
│       ├── manifest.json
│       ├── input.schema.json
│       ├── skills/
│       │   ├── generator/SKILL.md
│       │   └── reviewer/SKILL.md
│       ├── prompts/
│       │   ├── generator.md
│       │   └── reviewer.md
│       ├── validators/
│       │   └── validator.py
│       └── fixtures/
└── young-contemporary/
    ├── template.json
    ├── acceptance/
    │   └── v1/
    └── versions/
        └── v1/
        └── ...
```

`versions/<version>/` 是不可变的完整运行包。`template.json` 是版本发布目录，
负责默认版本、draft/active 状态和验收证据引用；升级发布状态可以修改
`template.json`，但不得修改已经计算摘要的版本运行包。模板不得从其他模板读取
Skill、Prompt、门禁或 fixture。

### 3.1 模板发布目录

根目录 `template.json` 至少包含：

- `template_id`
- `display_name`
- `description`
- `default_version`
- 版本列表
- 每个版本的 `draft` 或 `active` 状态
- 每个 active 版本的自动化测试证据和真实 Pi 验收报告相对路径

同一模板最多声明一个默认版本。存在默认版本时，它必须存在并处于 active；
只有 draft 版本的模板可以省略 `default_version`，并声明一个
`development_version` 供开发验收 CLI 使用。普通生产 Case 只能使用 active
版本；draft 版本只能创建不可交付的模板验收 Case。

### 3.2 版本 Manifest

`manifest.json` 至少包含：

- `template_id`
- `template_version`
- 输入 Schema 相对路径
- 生成和审核 Skill 相对路径
- 生成和审核 Prompt 相对路径
- 可选模板门禁入口
- 三 Agent 推荐模型与 thinking
- 模板 SDK 版本

模板 ID 使用稳定的小写 kebab-case；版本目录显式使用 `v1`、`v2`。同一
`template_id + template_version` 的文件内容不得原地修改，变更必须发布新版本。

## 4. 输入协议

模板使用受限 JSON Schema 声明输入。第一版山歌和年轻风格模板均定义以下字段：

| 字段 | 类型 | 必填 | 含义 |
|---|---|---:|---|
| `reference_lyrics` | string | 是 | 对标歌词 |
| `golden_line` | string | 否 | 固定金句 |
| `imagery` | string[] | 否 | 需要形成语义或画面的意象 |
| `avoid_terms` | string[] | 否 | 宽松规避词 |
| `rhyme` | string | 否 | 韵脚要求 |

平台使用受限的 JSON Schema 2020-12 子集。根必须为 object，只允许
`properties`、`required`、`additionalProperties: false`；字段只允许 string
或 string array，并可使用 `title`、`description`、`default`、`minLength`、
`maxLength`、`minItems`、`maxItems` 和 string `items`。禁止 `$ref`、`pattern`、
`format`、组合器和条件关键字。Schema 文件不超过 64 KiB、字段不超过 16 个、
嵌套深度不超过 3。

平台先校验原始 JSON 类型和大小，再使用 NFC 规范化字符串、去除首尾空白；
数组去除空项并按首次出现顺序去重，最后对规范化结果再次执行 Schema 校验。
缺失或规范化为空的 `golden_line` 在规范化 JSON 中保持字段缺失，通过第二次
Schema 校验后才在 typed runtime object 中表示为 `None`。所有门禁、Prompt 和
返修分支必须显式处理，不允许对空字符串执行子串判断。模板可以在未来增加自己的
字段，但不能绕过平台输入大小上限或受限 Schema 子集。

语义规则：

- 对标歌词只能用于学习题材组织、情绪、叙事和语言密度；除用户金句外，不得
  复制完整句子或明显特征短语。
- 有金句时，第 9 行和第 13 行必须完整等于金句，且不得在其他位置出现。
- 没有金句时，不执行金句位置门禁，第 9、13 行由生成 Agent 正常创作。
- 意象必须形成对应画面或语义，不要求逐字命中，由审核 Agent 判断。
- 韵脚是生成与审核的业务约束，不执行机械拼音硬门。
- 规避词先执行 NFC、trim、去空和按输入顺序去重。每行从左到右扫描；同一位置
  匹配多个词时取最长词，等长时取输入顺序靠前者，命中后前进该词长度，因此嵌套
  与重叠片段不会重复计数。同词在不同位置重复出现仍重复计数。整首总次数 0–4
  次允许，达到 5 次时硬门失败。
- 设必须消除的命中数为 `总次数 - 4`。从含命中的行中选择命中数之和足够的最少
  行数；存在并列时选择字典序更靠后的行号集合，优先冻结较早内容。返修后重新扫描
  全文，未降到 4 次以内不得继续。

## 5. 平台与模板职责

### 5.1 平台公共能力

- 通用总控 Skill 和通用运行 Prompt。
- Case、Turn、Attempt 状态机。
- 三 Agent 固定路由。
- Pi 进程、流式事件、停止、重试和 Session 管理。
- JSONL journal、SSE、快照和恢复。
- 16 行、四段四行、无标点、非金句行不重复等公共硬门。
- 可选金句位置硬门。
- 用户规避词次数门禁。
- 定点返修、冻结行逐字比较。
- 模板注册、输入校验、模板快照和模板门禁子进程。
- 最终交付否决权。

### 5.2 模板能力

- 输入 Schema。
- 生成 Skill 与审核 Skill。
- 生成风格 Prompt 与审核标准 Prompt。
- 可选、确定性的风格专属门禁。
- 推荐模型与 thinking。
- 自动化 fixture、风格负控和验收报告。

模板不能拥有总控 Skill，不能复制或覆盖通用运行协议，不能改变工作流。

## 6. Prompt 组合

平台保留通用运行 Prompt，负责：

- Case 和版本事实。
- `allowed_lines`、`locked_lines`。
- 当前唯一歌词版本。
- 允许动作和输出业务语义。
- Session 与冷审约束。

模板 Prompt 只负责风格业务：

- 生成 Prompt 描述核心风格、语言方式、题材处理和输入字段使用方法。
- 审核 Prompt 描述同一风格的通过标准、局部问题和结构问题。

运行时以固定顺序组合平台 Prompt、模板 Prompt、代码 envelope 和本轮业务输入。
Agent 使用自然业务输出，中间件继续负责语义提取，不要求模型优化 JSON 格式。

## 7. 注册与生命周期

服务启动时扫描 `templates/`。注册器进行静态校验：

- 目录、ID、版本一致。
- 模板发布目录、版本 Manifest 字段和相对路径合法。
- 路径不能逃逸模板版本目录。
- 输入 Schema 位于允许子集内。
- 生成和审核 Skill、Prompt 存在且非空。
- 门禁入口满足 SDK 合同。
- 推荐模型配置格式合法。
- active 版本具有自动化和真实 Pi 验收证据引用，且证据路径位于模板目录内。

单个模板非法时只禁用该模板并保存机器可读原因，不阻止其他模板和服务启动。
draft 模板可以被发现、校验，并通过本地 CLI 创建
`case_kind=template_evaluation` 的验收 Case；这类 Case 允许总控产生 `DELIVER`
决策 token，以便验证完整生产联合谓词，但 evaluation 状态机只能把该 token 映射为
`evaluation_complete` 并记录 `delivery_predicate=true`，执行层不注册任何外部
交付副作用。它证明“若为生产即可交付”，但不会实际交付。普通 API 不能用 draft
创建 Case。active 模板才可创建生产 Case；激活后可以追加一次真实生产交付 smoke
test，但它不参与首次激活的循环依赖。

`GET /api/templates` 默认只返回 active 模板；显式开发参数可以返回 draft 和禁用
原因。普通 API 不返回 Prompt、Skill 正文、绝对路径或认证信息。

## 8. Case 创建与模板冻结

新模板 Case 请求包含：

- `template_id`：必填。
- `template_version`：选填。
- `inputs`：必须符合模板输入 Schema。
- 可选三 Agent 模型覆盖。

未指定版本时解析 manifest 声明的默认版本，响应必须返回实际版本。创建 Case 前
必须完成模板状态、输入、模型和快照校验；任何失败不得留下半成品 Case 目录。

创建成功采用同文件系统的原子发布：

1. 解析发布记录，但不把扫描结果当作最终可信输入。
2. 在 Case 根目录创建权限为 0700 的同级隐藏临时目录
   `.<case_id>.tmp-<random>`。
3. 只复制版本目录内的普通文件，拒绝符号链接、硬链接逃逸、设备、FIFO 和 socket；
   第一版默认最多 128 个文件、单文件 1 MiB、总计 8 MiB。打开源文件时使用
   no-follow 能力并在复制前后比较 stat，发现并发变更则中止。
4. 只对临时目录里的私有副本执行路径、Schema、Skill、Prompt、门禁与 Manifest
   校验，不再读取源模板。
5. 按相对路径字节排序，用“路径字节长度 + 路径字节 + 内容长度 + 内容字节”的
   定长分帧流计算 SHA-256，避免拼接歧义。
6. 在 Case 发布文件锁内重新读取发布记录和 active attestation，要求私有副本摘要
   等于 attestation 的 `template_digest`；draft evaluation 则要求等于本次待验收
   摘要。随后写入规范化输入、provenance、`case_kind`、
   `creation_schema_version`、模板摘要和平台运行合同摘要。
7. 在临时目录内写入并 fsync `case_created` journal、初始状态和
   `ready_to_publish` marker，将模板或 legacy 运行快照文件设为只读，再逐目录
   fsync。
8. 原子 rename 到最终 Case 目录，成功后只需原子更新 Case 索引；任何发布前失败
   不留下可见 Case。rename 后必须 fsync Case 根父目录，再发布索引。
9. 启动时在发布锁内处理有完整 ready marker、私有副本摘要匹配且最终 ID 不存在
   的遗留临时目录，并按 `case_kind` 使用独立恢复谓词：
   - template production：当前版本仍 active，当前 attestation 摘要和 marker 中的
     template/runtime digest 全部一致；
   - template evaluation：版本仍存在且状态为 draft 或 active，当前版本摘要等于
     marker 的 template digest，marker 的 runtime digest 等于当前合同；
   - legacy-v1：当前 legacy bundle 与平台运行合同摘要都等于 marker。
   只有对应谓词成立才完成 rename；否则移动到可诊断的
   `orphaned-case-builds/`，不得当成正常 Case 或静默删除。
10. 后续 Agent 调用和门禁只使用 Case 模板快照，不再读取全局模板目录。

Case 还冻结 `platform_runtime_contract_version` 和摘要。摘要覆盖通用 Prompt、
公共硬门、业务合同、状态转换、Pi 适配器以及模板 SDK 清单。第一版不提供兼容
适配器；恢复时模板快照或平台运行合同不一致，可恢复的非终态 Case 进入终态
`quarantined`，原因分别为 `template_snapshot_invalid` 或
`runtime_contract_incompatible`。任何 `is_terminal=true` 的 Case，无论 delivered、
cancelled、failed 或其他终态，都保持原状态，只附加不可变更的 compatibility
warning。隔离 Case 仍可查看证据，但所有
run/retry/continue/stop/deliver 动作均被代码拒绝，不得回退全局模板、默认模板或
人工强行继续。

每次总控/生成/审核 Agent 调用、每次公共或模板门禁执行以及最终 delivery 前，平台
都重算只读运行快照摘要并与 provenance 比较；不一致时在调用前进入 quarantine。
因此实时进程中发生的误修改也不能影响下一次业务动作或交付。

## 9. 模板门禁隔离

模板门禁通过平台 SDK 的固定 JSON 输入/输出合同运行：

输入只包含规范化模板输入、当前完整歌词、内容版本和公共硬门摘要。输出至少包含：

- `checks[]`，每项包含稳定 ID、`passed`、证据、问题行号和建议返修范围
- 可选的插件自报 `pass`，仅用于一致性检查，不作为平台真值

配置了模板 validator 时 `checks` 必须至少包含一项；完全没有 validator
entrypoint 的模板才跳过模板门禁层。平台校验检查项 ID 唯一、行号为 1–16、范围
只能是 `local` 或 `structural`。
失败的 local 检查必须给出非空行号；structural 检查统一开放 1–16 行；通过项不得
声明问题行。平台以 `all(check.passed)` 重算最终 `pass`；插件自报值或字段间不一致
均视为非法输出。

模板门禁运行在独立 Worker 子进程，使用最小环境变量、独立只读模板副本、私有
工作目录、JSON stdin/stdout、时间/CPU/内存/进程数/输出大小限制和进程组清理。
第一版只允许 Python 标准库和平台 SDK，不支持模板 requirements 或运行时安装
依赖。默认墙钟 10 秒、CPU 5 秒、内存 256 MiB、子进程数 8、stdout/stderr 各
1 MiB；平台测试中允许注入更小值。这里的 Worker 是故障隔离，不是防恶意代码的
安全沙箱；第一版威胁模型只允许仓库内、经 Git 审查的受信任模板，不开放上传或
第三方模板。宿主机级网络与文件系统沙箱留到不受信任模板阶段。

超时、崩溃、非零退出、非法 JSON、越界行号或非法范围均 fail closed，并进入
可解释的 `waiting_human`，不得继续审核或交付。模板或运行合同损坏不属于可重试
业务失败，直接进入 `quarantined`。

`waiting_human` 由 blocking code 决定允许动作，而不是共用“继续到某 Agent”：

- `template_gate_timeout/crash/invalid_output`：只允许 `retry_gate` 或 cancel。
- `repair_budget_exhausted/no_safe_scope`：只允许补充人工决定或 cancel，不可直接
  跳审核。
- provider/model 故障：只允许按 Case 冻结的原模型配置重试或 cancel；更换模型必须
  创建新 Case。
- quarantine：不允许任何执行动作。

所有审核入口重新断言当前版本的公共硬门与模板门禁均通过；所有 delivery 入口再
断言两层门禁、最新冷审结果、Session 新鲜度和总控决策，不能依赖上一次路由缓存。

每个歌词版本固定执行：公共硬门 → 模板门禁 → 新审核 Session 冷审。公共硬门或
模板门禁 `pass:false` 时，由平台从失败检查生成 RepairTicket：local 只开放问题
行，structural 开放 1–16 行，其余行逐字冻结；共用 Case 返修预算。返修后生成
新版本并重新执行两层门禁。预算耗尽或无法形成安全返修范围时进入
`waiting_human`。交付条件必须同时满足公共硬门通过、模板门禁通过、冷审通过且
总控选择交付，缺一不可。

主观风格不使用机械词库门禁。年龄感、语气、画面、题材处理和韵脚自然度由模板
审核 Agent 判断。

## 10. 年轻风格模板 v1

目标人群为 18–30 岁，采用现代中文流行歌词表达：

- 语言自然、当代，不要求山歌腔或地方民歌词汇。
- 使用具体生活场景和动作承载情绪。
- 叙事视角符合年轻人，但不依赖年龄数字或身份标签。
- 不强制校园、爱情等题材；题材从对标歌词和输入提取。
- 网络热梗和流行词可以偶尔自然出现，不得堆砌。
- 避免空泛青春口号、低幼表达和刻意古旧措辞。
- 16 行必须有事件或情绪推进，不得只是同义句重复。

少数行风格不符时返回具体行号做局部返修；整首叙事视角不符时返回结构性返修，
允许重写全部 16 行。审核不打分，只返回通过或返修、行号、范围和具体证据。

年轻模板不维护“陈旧词、低幼词、网络热梗”代码黑名单。

## 11. 模型关系

模板声明三个 Agent 的推荐模型与 thinking。创建 Case 时允许调用方覆盖模型，
但不能覆盖模板绑定的 Skill、Prompt 或门禁。创建成功后模型配置冻结，不允许
Case 内改配；需要更换 provider/model/thinking 时必须创建新 Case。

创建前发现模型未配置则拒绝创建。运行中额度或调用失败沿用现有重试和
`waiting_human` 机制，不自动降级或切换模型。

## 12. Case 索引与兼容策略

- 新创建 Case 都持久化 `case_kind` 与 `creation_schema_version`：
  `template_production/template-case-v1`、`template_evaluation/template-case-v1`
  或 `legacy/legacy-v1`。
- 只有缺少 `creation_schema_version` 的历史 Case 才推断为
  `historical_legacy`，保留查看和证据回放但不允许继续运行。
- 新建 legacy Case 明确标记为 `legacy/legacy-v1`，继续沿用当前可恢复行为。
- 当前页面在新前端完成前继续可用。
- legacy 创建入口维持原山歌请求合同和行为，明确标记 legacy。
- 新模板 Case 通过新模板 API 创建。
- 后续新前端上线并完成迁移后，再单独决定 legacy 入口下线时间。

兼容入口不得伪装成新模板 Case，也不得将旧的自由风格字段静默解释为新模板
字段。每个新建 legacy Case 在创建时复制并冻结平台提供的 `legacy-v1` 兼容运行包，
包含现有生成/审核 Skill、Prompt、合同和适配器摘要；RoleProfile 通过该 Case 私有
兼容包解析，不依赖模板快照或可变的全局 `skills/`。兼容包同样执行原子发布和平台
运行合同校验。

生产 Case 和 draft 验收 Case 使用不同根目录及不同索引：
`data/cases/` 与 `data/template-evaluations/`。开发 CLI 只能写验收根目录，不与
在线服务共享 Case/index writer；它仍使用独立文件锁避免两个 CLI 并发写同一验收
索引。

平台维护包含全部生产 Case 的轻量持久索引，并在启动时与 Case 目录做增量对账；不再
只加载最近十个目录。启动时只急切恢复 active、waiting_human 和 quarantined
元数据，历史详情按请求惰性加载。任何损坏 Case 都以带原因的轻量记录出现在列表，
不得静默跳过。索引写入使用临时文件、fsync 和原子替换；Case 目录是恢复真值，
索引缺失或落后时只能重建，不得据此删除 Case。

## 13. API

第一版后端接口至少包括：

- `GET /api/templates`
- `GET /api/templates/{template_id}`
- `GET /api/templates/{template_id}/versions/{version}`
- `POST /api/template-cases`：新模板 Case 创建接口
- `POST /api/cases`：保持现有 legacy Case 创建合同

模板详情返回公开元数据、状态、具体版本、输入 Schema 和推荐模型，不返回内部
生产策略正文。

## 14. 模板开发工具

提供命令行校验工具，支持：

- 校验单个模板版本。
- 扫描全部模板并打印注册状态。
- 校验 Manifest、Schema、路径和 SDK 合同。
- 运行确定性 fixture 和模板门禁。
- 输出机器可读结果，供自动化测试使用。

开发 CLI 另提供 draft 验收命令：在独立验收根目录创建不可交付的
`template_evaluation` Case，
运行真实 Pi 正常 Case 和风格负控返修 Case，并输出机器可读 promotion
attestation 草稿。

模板激活是离线操作：CLI 检测服务 PID/运行锁，服务运行时拒绝修改发布记录。
激活成功后必须重启服务，由启动扫描一次性加载新的 registry generation；第一版
不支持热加载。

第一版不提供可视化模板编辑器、网页上传、远程下载、第三方模板市场或模板依赖
自动安装。新增模板通过 Git 提交和代码审查进入仓库。

## 15. 验收

模板运行时必须覆盖：

- 合法、draft、非法和路径逃逸模板注册。
- Schema 类型、必填字段和边界输入。
- 模板默认版本和显式版本解析。
- active 证据要求。
- Case 创建原子性和模板快照摘要。
- 创建期间源目录并发变更、符号链接、硬链接逃逸、特殊文件、文件数量和大小上限。
- rename 前崩溃、ready 临时目录恢复、残缺临时目录隔离，以及复制摘要与 active
  attestation 不一致时拒绝发布。
- 三种 case_kind 的 ready 恢复谓词、模板已停用/换摘要、rename 后父目录 fsync
  崩溃边界。
- 快照损坏恢复 fail closed。
- 模板门禁成功、超时、崩溃、fork 子进程清理、输出上限、非法输出和越界行号。
- Worker 最小环境中不包含密钥；受信任代码边界明确，不把 Worker 测试宣称为恶意
  代码沙箱证明。
- 公共硬门与模板门禁顺序、两层重跑、修复预算和交付联合谓词。
- 门禁自报 pass 与检查项冲突、通过项带问题行等不变量。
- 配置 validator 却返回空 checks 时 fail closed；无 validator 时明确跳过。
- 可选金句。
- 规避词 0、4、5 次、嵌套/重叠、等长词和最小返修并列范围。
- 模型推荐值、覆盖和不可用失败。
- Case 创建后拒绝模型改配；原模型重试保留 Session/provenance。
- live Case 中修改只读 Skill/Prompt 后，下一次 Agent/门禁/交付前 quarantine。
- Case 索引完整性、损坏记录可见、旧 Case 只读与新 legacy 页面回归。
- 平台运行合同版本不兼容进入 quarantine，所有人工 continue 动作被拒绝。
- 已交付/取消 Case 在合同不兼容时保持终态并显示只读 warning。
- failed 等所有其他终态同样保持，不误转 quarantine。
- evaluation 的 DELIVER token 只进入 evaluation_complete，断言无交付副作用。
- 各 blocking code 的动作矩阵、门禁故障不能跳审核、审核/交付入口重验前置条件。
- production/evaluation 根目录与索引隔离、两个 evaluation CLI 并发互斥。
- 在线激活拒绝、离线激活后重启可见、新 legacy Case 私有兼容包恢复。
- 并发或重复激活、默认版本冲突和 attestation 摘要不匹配。

每个 active 模板最低需要：

1. 自动化机制测试。
2. 一个正常真实 Pi evaluation Case，完成生成、冷审和总控交付决策，并以
   `delivery_predicate=true` 进入 `evaluation_complete`。
3. 一个风格负控 Case，审核必须打回并完成正确返修。
4. 验收报告直接展示输入、关键 Agent 输出、完整歌词、Session 变化、模板版本、
   摘要和未解决问题。
5. `acceptance/<version>/attestation.json` 记录模板运行包摘要、平台运行合同摘要、
   自动化命令与结果摘要、正常和负控 Case ID、返修闭环及新审核 Session ID、
   脱敏公开报告路径和私有证据的不透明引用。注册器必须验证 attestation 与待激活
   版本摘要一致，而不是只检查文件存在。

evaluation Case 完成后先写入 seal marker、内容摘要并把 journal/artifact 设为
只读；后续写入会使 seal 校验失败。

激活命令获取模板发布锁，重新扫描版本和 attestation，以
`template_id + version + template_digest + 当前发布记录摘要` 做 compare-and-swap，
并从只读 evaluation Case journal、歌词 artifact、门禁结果和 Session 记录逐字段
重算：正常 Case 的 `delivery_predicate=true`、负控实际失败、RepairTicket 范围、
冻结行一致、返修后两层门禁通过以及新审核 Session。重算结果必须与 attestation
完全一致，再通过临时文件、fsync 和原子替换更新 `template.json`。并发激活、重复
激活、陈旧或可写验收证据、默认版本冲突必须明确失败，不能静默覆盖。

自动化和负控使用可公开提交的精简物料。年轻模板正式激活前，还需要用户提供一组
真实生产输入完成 `template_evaluation` Case 验收；原始生产物料与未脱敏模型
输入保存在 Git 之外，仓库只提交脱敏报告和 attestation。在该输入缺失前模板保持
draft，且其 `template.json` 可以没有 `default_version`。激活后可选运行一次正常
生产 Case 交付 smoke test，并将结果追加为独立证据，不回写已冻结的首次激活证明。

## 16. 第一阶段范围

包含：

- 模板目录协议与注册器。
- 受限输入 Schema。
- 模板查询与创建 API。
- Case 模板快照。
- 模板门禁子进程和 SDK。
- 现有山歌能力迁移为模板。
- 新增年轻风格 draft 模板。
- CLI 校验工具。
- 自动化、负控和真实 Pi 验收。
- legacy 页面与旧 Case 回归。

不包含：

- 页面重构或模板选择 UI。
- 中年风格模板。
- 不同歌词结构。
- 动态 Agent、工作流或 Session 策略。
- 模板继承、组合或热更新。
- 上传、下载、市场和第三方依赖。
