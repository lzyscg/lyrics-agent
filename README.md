# Pi 歌曲生产对话泳道 Lite

固定展示总控、生成、审核三个真实 Pi Agent 的本地单用户体验版。

本目录是一个独立可运行项目：歌词硬门 Validator 已随 Lite 一并提供，不会读取或
修改外部 Supervisor Runtime。

当前状态：代码提供的是**内部受控试用版**，不是面向外部分发的正式产品。现有
机制和自动化测试不替代干净 Windows x64 的真实包、真实 OpenCode Key 和至少一例
`delivered` 山歌 Case 验收；尚未执行的项必须如实保留为未通过，而不能由静态测试补写。

## 安全边界

- 服务只允许绑定 `127.0.0.1`。
- 原始运行数据默认写入仓库外的当前用户私有目录，权限必须为 `0700`。
- thinking 属于敏感本机诊断数据，默认折叠且不进入下游 Agent 上下文。
- 不要把运行目录、API Key、Token 或授权头提交到 Git。

## 启动

```bash
python3 -m pip install -r requirements.txt
PI_SWIMLANE_PORT=8791 ./start.command
```

默认入口是 `http://127.0.0.1:8791/tasks`。生产台使用独立页面和可复制的 URL：

- `/tasks`：Case 粒度的生产任务中心，查询、状态和模板筛选保留在 URL。
- `/tasks/new`：四步新建任务，依次冻结模板、业务输入、三 Agent 配置和确认信息。
- `/cases/{case_id}?tab=process|artifacts|info`：生产过程、歌词产物和只读 Case 快照。
- `/templates` 与 `/templates/{template_id}`：模板目录及安全详情。

模板目录只允许 `active` 模板进入生产。`draft` 模板仅展示安全摘要，不请求
Runtime、Skill 或完整版本详情。

### Agent 模型选择

“Agent 模型配置”区域会读取本机 Pi 模型目录。总控、生成、审核 Agent 可分别
选择已配置的提供商、模型和 thinking 等级。创建任务后，这三个选择会固化为
Case 配置并显示在对应泳道头部。

运行中或历史 Case 不允许切换模型：总控和生成需要维持 Case Session 的上下文
一致性，审核虽然每个歌词版本使用新的冷 Session，也会沿用该 Case 锁定的审核
模型。需要比较另一组模型时，请新建生产任务。

## 验证

```bash
.venv/bin/python -m py_compile app/*.py
.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.cjs
.venv/bin/python scripts/run_real_neg_ph009_l4.py
.venv/bin/python scripts/probe_real_pi_stop.py
git diff --check
```

完整证据见
[`reports/PI歌曲生产对话泳道Lite验收报告.md`](reports/PI歌曲生产对话泳道Lite验收报告.md)。
本次流程与页面分层迭代证据见
[`reports/泳道流程与任务分层迭代验收.md`](reports/泳道流程与任务分层迭代验收.md)。
Case 级模型选择证据见
[`reports/case-agent-model-selection-acceptance.md`](reports/case-agent-model-selection-acceptance.md)。
分层 UI、响应式/无障碍、真实 Pi Case 与定点返修证据见
[`reports/歌词生产台分层UI验收报告.md`](reports/歌词生产台分层UI验收报告.md)。

### Windows 便携内部试用边界

Windows x64 包由受审计的 no-Key 基础 ZIP 与受控环境中的本地 Key 注入组成。自动
CI 只保存 no-Key ZIP、SHA-256、审计报告和 no-provider fail-closed 证据；configured
ZIP、`runtime.env`、Key、Case journal、sessions 和 thinking 都不能上传或提交。

真实 provider smoke 只在带审批的手动工作流中执行：从含中文和空格的路径启动，
确认包内 Python/Node/Git/Pi、health identity、锁定的
`opencode/deepseek-v4-flash`、`mountain-song/v1`、单例、安全 stop/restart 与 Case
index；最多尝试三个公开夹具 Case，至少一个真实 `delivered` 才能作为 Windows x64
试用门槛。

当前 Windows 实机和真实 Key 验收尚未在本提交中执行，详见
[`reports/windows-portable-trial-acceptance.md`](reports/windows-portable-trial-acceptance.md)。
Agent Loop v2 仍会在模型协议、硬门、额度或网络失败时 fail-closed 并进入人工处理；
它不承诺模型可用性、自动交付或多用户/远程生产能力。

## 实现范围

- 三个固定泳道分别展示总控、生成和审核 Agent。
- 每个 Agent Turn 聚合成一张轮次卡片，展示业务输入、脱敏模型输入、默认折叠
  thinking、最终输出和相邻轮次路由。
- 主链路为“总控初始化 → 生成 → 审核 → 总控终审”；代码硬门失败和审核打回
  直接返回生成，不再增加无业务价值的总控往返。
- 代码拥有状态、版本、冻结行、允许动作与六项硬门；总控不能越权交付。
- 总控和生成在 Case 内保持 Session；每个歌词版本使用新的审核 Session。
- 任务中心以 Case 为一行；过程页固定展示三个 Agent 泳道，窄屏保留三列并允许
  横向滚动。
- JSONL journal 支持 SSE 续传、页面回放、最近 10 个 Case 和 orphaned 启动恢复。
- 支持停止当前 Agent、取消 Case、人工继续、歌词版本、行级 Diff 与最终交付。
- 支持在创建 Case 时分别锁定三个 Agent 的 Pi provider、model 与 thinking；
  选择、实际模型输入事件和 Pi 模型回执可相互核对。
- 提供跳转主内容、路由状态播报、错误告警、语义表头、证据抽屉焦点圈闭与
  `prefers-reduced-motion` 降级。

## 已知限制

- Lite 是本机单用户体验版，不提供鉴权、远程部署或多用户并发。
- 真实模型输出可能不满足审核协议；生产链会 fail-closed 并等待人工，不把模型
  文本中的“通过”直接等同于可交付状态。
- `NEG-PH009-L4` 是独立的真实 Pi 定点返修验收夹具，其通过不替代普通 Case
  的端到端交付验收。
- 当前硬门不包含参考歌词相似度或版权风险检测；最终歌词仍需人工生产审阅。
- 模型目录能判断 Pi 是否配置了 provider 凭证，但不能预知账户剩余额度；额度
  耗尽时仍按现有 known-failed 和 fail-closed 机制停止，不会继续错误流转。
