# Plan: 风格生产模板运行时
_Locked via grill-me-codex — Codex + 用户_

## Goal

在不改变固定三 Agent 工作流、4×4 歌词结构和现有 Supervisor Runtime 的前提下，
把 Pi 歌曲生产 Lite 改造成可按 Case 指定风格模板的运行时。每个模板以不可变
版本目录封装输入 Schema、生成/审核 Skill、风格 Prompt、可选门禁、推荐模型和
验收证据；平台负责注册、隔离、快照、公共硬门、Session、路由和 fail-closed。
第一版迁移山歌模板并新增年轻风格 draft 模板，后端先行，前端重构另立阶段。

## Approach

1. 定义并测试模板发布目录、不可变版本 Manifest、精确受限的 JSON Schema
   2020-12 子集、模板状态、Case 类型和公开元数据合同。
2. 实现启动扫描注册器；非法模板隔离，active/draft 分离，draft-only 模板可无默认
   版本，路径必须局限在版本目录。
3. 实现模板开发 CLI，复用注册器与门禁合同完成静态校验、确定性 fixture 和
   独立验收根目录中不可交付的 `template_evaluation` 真实 Pi 验收；以生产联合
   谓词为真进入 `evaluation_complete`，总控 `DELIVER` token 不产生交付副作用。
4. 将平台公共 4×4 门禁改为显式支持 `golden_line=None`，并按已锁定的 NFC、
   最长匹配和并列保留早期内容规则实现规避词计数与最小问题行。
5. 定义模板门禁 SDK、检查项不变量和平台重算规则，在故障隔离 Worker 中执行；
   配置 validator 时拒绝空 checks；设置最小环境、资源/输出限制和进程组清理，
   所有异常 fail closed。
6. 增加模板查询 API，只公开元数据、状态、Schema 和推荐模型。
7. 增加 `POST /api/template-cases` 合同：模板 ID 必填、版本选填、输入由模板
   Schema 校验；保留 `POST /api/cases` 作为 legacy 合同。
8. 创建 Case 时在同级临时目录复制普通文件，限制数量/大小，校验私有副本并计算
   长度分帧摘要；在发布锁内重读 attestation 并匹配摘要，在临时目录先持久化
   `case_created`、初始状态和 ready marker，fsync 后原子 rename；启动时恢复或
   隔离遗留临时目录，按 production/evaluation/legacy 三类恢复谓词重验 marker
   摘要，rename 后 fsync 父目录。
9. 定义并冻结平台运行合同版本/摘要；把通用运行 Prompt 与模板生成/审核 Prompt
   显式组合，总控保持平台通用 Skill。
10. 让 RoleProfile 从 Case 模板快照解析经校验的 Skill 路径、Prompt bundle 和推荐
    模型；PiStreamRunner 必须使用这些值，审核调用不得覆盖模板 Prompt；每次调用、
    门禁和 delivery 前重验只读快照摘要。
11. 让 journal、public state、持久 Case 索引和 provenance 记录 Case 类型、模板 ID、
    版本、模板摘要、平台合同摘要和门禁结果。
12. 恢复时校验模板和平台合同摘要；损坏或不兼容进入终态 `quarantined`，列表仍
    可见，但代码拒绝 run/retry/continue/stop/deliver；所有既有终态均保持原状态
    并只附加兼容性警告。
13. 明确定义每版本公共硬门 → 模板门禁 → 新审核 Session 的路由、共享返修预算、
    RepairTicket 构造、两层重新验证和联合交付谓词；为每个 blocking code 固定
    allowed-actions matrix，门禁故障不能直接跳到 Agent。
14. 实现全量轻量 Case 索引与惰性详情加载，不再截断最近十个或静默跳过损坏 Case。
15. 迁移现有山歌能力为 `mountain-song/v1`；仅无 creation schema 的历史 Case
    只读，新建 legacy Case 冻结 `legacy-v1` 兼容运行包并保持可恢复，页面入口
    保持现状。
16. 新增 `young-contemporary/v1` draft 模板，实现已确认的年轻风格生成与审核标准。
17. 生成并校验绑定模板摘要、平台合同摘要、Case/Session 和返修闭环的机器可读
    attestation；激活命令从只读验收 journal/artifact 逐字段重算事实，生产原始
    物料留在 Git 外，只提交脱敏报告。
18. 完成注册、Schema、原子快照、Worker 故障隔离、quarantine、Case 索引、可选
    金句、规避词边界、兼容和模型覆盖测试。
19. 使用可提交精简物料运行正常、负控、返修和新审核 Session 案例；用户提供真实
    输入后再决定年轻模板是否从 draft 激活。
20. 分阶段提交：协议/注册、公共门禁、隔离执行、Case/API、山歌迁移、年轻模板、
    验收证据分别保留回滚点。

## Key decisions & tradeoffs

- 选择“自包含模板包 + 固定平台核心”，不做 Profile 堆叠或动态工作流插件。
- 所有模板固定 16 行四段四行，结构门禁由平台统一，模板只改变风格与审核口径。
- 输入由模板 JSON Schema 声明；第一版固定五字段，只有对标歌词必填。
- 总控通用，生成/审核 Skill 模板化，避免治理规则随模板漂移。
- 模板 Prompt 只包含风格业务，运行协议由平台组合，避免协议复制。
- 模板版本运行包不可变；draft/active 和验收证据保存在版本目录外的发布记录。
  Case 保存私有运行包快照而非运行时读取全局目录，牺牲少量磁盘换取复现。
- 模板门禁 Worker 只用标准库/SDK并设置资源边界，目标是主服务故障隔离；它不被
  宣称为防恶意代码沙箱，因此第一版只接受 Git 审查的受信任本地模板。
- 主观风格由独立审核 Agent 判断；代码只检查确定性规则，避免机械风格黑名单。
- 规避词不是零容忍；总出现次数达到 5 次才失败，并只开放最小返修行。
- active 必须具备自动化与真实 Pi 证据，目录合法不能替代质量验收。
- 模型可以覆盖模板推荐值，但运行中绝不自动切换，避免 Case 行为漂移。
- 模型只在 Case 创建时可覆盖；创建后冻结，更换模型必须创建新 Case。
- 后端模板系统先行；现有页面通过 legacy 入口继续工作，完整前端另立项目。
- 旧无模板 Case 只读，不尝试推断或补造模板元数据。
- draft 通过 CLI 运行不可交付验收 Case，解决“未 active 不能验收、未验收不能
  active”的生命周期死锁。
- 模板和平台运行合同分别摘要；第一版遇到合同不兼容直接 quarantine，不冒险兼容。
- 激活必须离线完成并重启服务加载新 registry generation，第一版不做热更新。

## Risks / open questions

- 年轻风格模板正式激活依赖用户提供一组真实生产输入；未提供前只能保持 draft。
- macOS 本地 Worker 不是恶意代码沙箱；第一版依赖受信任 Git 模板、代码审查、
  最小环境、受限输入输出和资源限制，不能开放不受信任模板上传。
- 中文韵脚和风格属于模型判断，真实审核可能存在漏检；报告必须把模型质量失败与机制
  失败分开记录。
- legacy 创建路径与新模板路径并存期间需要明确 API 命名，防止调用方误把 legacy
  Case 当成已模板化 Case。

## Out of scope

- 页面重构、模板选择 UI 和模板编辑器。
- 中年风格及更多生产模板。
- 主歌/副歌等非 4×4 结构。
- 模板改变 Agent 数量、路由、Session 或状态机。
- 模板继承、混入、热更新和运行中切换。
- 网页上传、远程下载、模板市场和自动安装依赖。
- 把旧 Case 迁移成可继续运行的模板 Case。
- 修改或替换现有 Supervisor Runtime。
- 对不受信任模板提供容器、网络隔离或宿主机安全边界。
