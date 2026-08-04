# Windows x64 免安装便携试用包设计

## 1. 目标与发布口径

为不具备模型配置和开发环境安装能力的生产人员提供一个 Windows 免安装便携包。生产人员解压后双击启动文件，即可在浏览器中使用 Pi 歌词生产台。

本版本的发布口径固定为“内部受控试用版”，不是无人值守的正式生产版。当前 `mountain-song/v1` 已有真实 Pi 交付 Case，但模型输出仍可能触发代码门禁、等待人工或取消。试用结果必须经过生产人员人工终审。

目标机器范围：

- Windows 10 专业版 22H2 或 Windows 11；
- Intel/AMD x64 处理器，不支持 Windows ARM；
- 无需管理员权限；
- 无需预装 Python、Node.js、Git 或 Pi；
- 需要能够访问 OpenCode API 和本机 `127.0.0.1`；
- 首发只开放已经激活的 `mountain-song/v1` 生产模板。

## 2. 已确认产品决策

1. 总控、生成、审核三个 Agent 暂时共用同一供应商、模型和 API Key。
2. 供应商固定为 `opencode`，默认模型为 `deepseek-v4-flash`。
3. 三个 Agent 的 thinking 等级继续分别使用 `medium`、`high`、`high`。
4. 模型配置放在包内独立环境文件中，后续更换生产专用 Key 时不修改代码。
5. 生产人员不安装依赖、不操作 Pi 配置、不编辑模板代码。
6. 便携包包含运行所需的 Windows x64 Python、Node.js、Pi 与 PortableGit/Git Bash。
7. Case、Session、日志与 PID 等运行数据写入当前用户的 `%LOCALAPPDATA%`，不写入程序包目录。

## 3. 方案选择

### 3.1 采用：完整运行时便携包

便携包内置完整运行环境，由 Windows 启动器设置私有 PATH 和环境变量后运行现有 FastAPI 服务。该方案体积预计为 200–350 MB，但不依赖目标机器的全局环境，故障也更容易定位。

### 3.2 不采用：PyInstaller 单文件

即使把 Python 服务打成单文件，真实 Pi 仍依赖 Node.js 和 Bash。单文件方案不能消除这些依赖，只会增加静态资源、模板路径、子进程和杀毒软件误报等额外风险。

### 3.3 不采用：Docker 或要求用户自行安装

Docker Desktop 仍然需要安装、权限和额外资源；要求生产人员安装 Python、Node.js、Git 或配置 Pi 与“一键运行”目标冲突。

## 4. 包目录

发布包解压后的稳定目录如下：

```text
Pi歌词生产台-Windows-x64/
├── 启动生产台.cmd
├── 停止生产台.cmd
├── 修改模型配置.cmd
├── 使用说明.md
├── RELEASE-MANIFEST.json
├── config/
│   ├── runtime.env
│   └── runtime.env.example
├── launcher/
│   └── windows_launcher.py
├── app/
├── templates/
├── static/
├── profiles/
├── skills/
├── fixtures/
└── runtime/
    ├── python/
    ├── node/
    ├── pi/
    └── git/
```

`runtime.env.example` 只包含占位符，可进入 Git。包含真实 Key 的 `runtime.env` 只在受信任机器的发布注入阶段生成，不进入 Git、CI 日志或无 Key 的基础产物。

## 5. 模型环境合同

首发环境文件合同固定为：

```dotenv
PI_PROVIDER=opencode
PI_MODEL=deepseek-v4-flash
PI_API_KEY=replace-with-temporary-opencode-key
```

启动器必须执行以下规则：

1. 只接受 UTF-8、每行一个 `KEY=VALUE` 的文件；不执行变量替换、命令替换或脚本语法。
2. 首发只允许 `PI_PROVIDER=opencode`，拒绝未知供应商。
3. `PI_MODEL` 必须是非空的裸模型名；组合后的实际 Pi 模型为 `opencode/<PI_MODEL>`。
4. `PI_API_KEY` 必须非空；启动器将其仅注入子进程环境变量 `OPENCODE_API_KEY`。
5. 禁止通过 `pi --api-key` 命令行参数传递 Key，避免凭证出现在进程命令行中。
6. 页面、API、Journal、日志和异常信息只允许显示 `key_configured=true/false`，不得显示 Key 全文、前后缀或摘要。
7. 配置错误时不得启动服务，也不得回退到目标机器已有的 Pi 全局账号。
8. 首发不支持任意自定义 API Base URL；需要自定义中转地址时另行扩展受校验的供应商配置合同。

应用运行时必须把这组供应商和模型覆盖为三个 Agent 的 Case 默认配置。新建任务页面以只读形式显示生效模型，不能让生产人员切换到没有对应凭证的供应商。Case 仍需冻结实际使用的 provider、model 与 thinking 证据。

## 6. Key 分发与安全边界

共享 Key 放入交付压缩包后，拿到压缩包的人员技术上能够读取它。首发必须明确这是临时内部方案，并采取以下控制：

- 使用单独创建、可随时撤销的临时 OpenCode Key；
- 不复用开发者个人 Key 或其他系统的 Key；
- 优先设置调用额度、有效期和供应商侧告警；
- 仅通过内部受控渠道分发配置后的压缩包；
- 泄露、人员变更或试用结束时立即撤销；
- 正式生产阶段迁移为服务端凭证代理，不再向客户端分发 Key。

构建流程必须产生两层产物：

1. 无 Key 的基础便携包，可进入受控构建产物；
2. 在受信任发布机器上注入 `runtime.env` 后生成的配置版压缩包，仅供内部试用分发。

配置版压缩包的文件名和 manifest 不得包含 Key。打包日志不得输出环境文件内容。

## 7. 内置运行时与可重复构建

构建只能在真实 Windows x64 环境或 Windows x64 CI 中执行。Mac 可以编写和审查构建脚本，但不能作为 Windows 可运行性的验收证据。

构建输入由 `packaging/windows/versions.lock.json` 管理，必须锁定：

- Windows x64 Python 3.12 运行时及 SHA-256；
- Node.js Windows x64 版本，且必须满足 Pi 要求的 `>=22.19.0`，并记录 SHA-256；
- `@earendil-works/pi-coding-agent` 版本 `0.81.1` 及完整依赖锁；
- PortableGit Windows x64 归档及 SHA-256；
- Python wheels 的锁文件和哈希。

锁文件缺失、下载摘要不匹配或依赖版本漂移时构建必须失败。构建不得从开发机的 `.venv`、全局 npm、`~/.pi` 或当前 Case 目录复制运行状态。

Python 依赖必须在 Windows 构建环境安装到便携 Python 的私有 `site-packages`。Pi 必须使用包内 Node 和包内 npm 依赖；Git Bash 路径必须由启动器显式传给 Pi 的私有配置目录，不读取用户全局 Pi 配置。

## 8. 启动、停止和数据目录

### 8.1 启动

`启动生产台.cmd` 只负责定位自身目录并调用包内 Python：

```text
runtime\python\python.exe launcher\windows_launcher.py start
```

启动器按顺序执行：

1. 校验目录完整性和 `RELEASE-MANIFEST.json`；
2. 读取并校验 `config/runtime.env`；
3. 创建 `%LOCALAPPDATA%\PiSongSwimlaneLite\` 私有数据目录；
4. 构造仅包含包内运行时的 PATH，并设置 `OPENCODE_API_KEY`；
5. 设置 `PI_CODING_AGENT_DIR`、`PI_SWIMLANE_DATA_DIR` 和日志目录；
6. 检查 `127.0.0.1:8791`：若已经是同版本健康实例则直接打开页面；若被其他程序占用则明确报错，不结束其他进程；
7. 以独立后台进程启动 Uvicorn；
8. 在限定时间内轮询 `/api/health`，校验应用标识与 release commit；
9. 健康后用系统默认浏览器打开 `http://127.0.0.1:8791/tasks`；
10. 失败时显示公开错误、日志位置和恢复建议，但不得显示 Key。

### 8.2 单实例与安全停止

启动器保存 PID、启动时间、可执行路径、release commit 和随机实例标识。重复启动不得创建第二个服务。

`停止生产台.cmd` 调用同一启动器的 `stop` 子命令。停止前必须验证 PID 对应的可执行路径、命令行、实例标识和健康端点；验证失败时不得调用 `taskkill`。正常停止必须先阻止新 Case，再等待当前请求边界完成；超出限定时间后提示用户选择，不默认强杀正在运行的 Agent。

### 8.3 本地数据

稳定目录为：

```text
%LOCALAPPDATA%\PiSongSwimlaneLite\
├── cases\
├── pi-agent\
├── logs\
├── run\
└── config-backup\
```

升级或替换程序包不得自动删除历史 Case。卸载说明必须分别提供“仅删除程序包”和“同时删除本机生产数据”两种操作，后者需二次确认。

## 9. 修改模型配置

`修改模型配置.cmd` 调用启动器的 `configure` 子命令。首发界面只允许修改 OpenCode 模型名和 API Key，供应商固定显示为 `opencode`。

保存规则：

- 不回显已有 Key；
- 用户留空表示保留旧 Key；
- 新配置先写临时文件、flush 后原子替换；
- 旧文件保存到 `%LOCALAPPDATA%\PiSongSwimlaneLite\config-backup`，备份不得进入日志；
- 正在运行时修改只对下次重启生效；
- 启动时页面必须显示当前 provider/model 和 Key 是否已配置。

生产人员正常试用不需要执行该入口。它主要供发布负责人以后替换生产专用 Key。

## 10. 应用代码适配边界

便携化允许修改以下范围：

- Windows 启动、停止、配置和构建脚本；
- 通用环境文件解析与公开配置摘要；
- Case 默认 provider/model 的环境覆盖；
- 本地数据目录、单实例和健康检查支持；
- Windows 使用说明和试用反馈说明。

不得借便携化修改歌词业务门禁、Supervisor Runtime、模板业务标准或 Agent Loop v2 状态机。当前 Agent Loop v2 未完成项必须继续作为已知限制，不得通过包装隐藏。

## 11. 用户体验与错误处理

生产人员只需要完成“解压 → 双击启动 → 浏览器生产”三步。

常见错误必须使用中文说明，并给出单一下一步：

- 包不完整：重新获取并完整解压；
- Key 缺失：联系发布负责人获取配置版；
- OpenCode 鉴权或额度失败：联系发布负责人更换 Key；
- 端口被占用：关闭提示中的占用程序或联系技术人员；
- 服务启动失败：提供日志目录按钮或可复制路径；
- Case 等待人工：回到泳道页面查看门禁与总控证据，不自动绕过质量门；
- 网络中断：保留 Case 和 Journal，不把未完成 Turn 标成已交付。

## 12. 构建和验收门

### 12.1 自动化构建检查

- Git 工作区必须可追溯到明确 commit；
- Python 编译和适用于当前版本的自动化测试必须运行并记录；
- Windows 包内依赖版本与 lock 文件完全一致；
- 所有下载文件 SHA-256 校验通过；
- 归档扫描确认不存在 `.git`、`.venv`、开发机 runtime、Case、Pi Session、日志、API Key 文件和用户主目录路径；
- 解压后的 manifest 文件摘要全部匹配；
- 无 Key 基础包启动时必须明确停在配置缺失，不访问模型。

### 12.2 Windows x64 免安装验收

在一台未安装 Python、Node.js、Git 和 Pi 的 Windows 10/11 x64 机器或干净 Windows x64 VM 中执行：

1. 在纯英文路径解压、启动、停止、重启；
2. 在中文和空格路径解压并完成相同验证；
3. 临时移除系统 PATH 中的 Python、Node、Git、Pi，证明只使用包内运行时；
4. 验证 provider 为 `opencode`、模型为 `opencode/deepseek-v4-flash`；
5. 运行一个真实 `mountain-song/v1` Case；
6. 页面直接展示三 Agent 关键输入输出、Session、门禁、完整歌词和最终状态；
7. 至少验证一次正常交付；模型质量失败时保留失败证据并新建 Case 重测，不篡改验收状态；
8. 验证重复启动不会产生第二实例；
9. 验证停止、重启后历史 Case 可回放；
10. 验证 API Key 不出现在页面、API、Journal、日志、进程命令行和发布 manifest；
11. 验证断网、无效 Key、额度失败、端口占用和包文件损坏均 fail-closed；
12. 杀毒软件或系统安全策略拦截时记录具体文件和告警，不指导生产人员关闭系统防护。

未完成真实 Windows x64 启动和真实 OpenCode Case 前，只能称为“Windows 包构建完成”，不能称为“生产人员可用”。

## 13. 发布物和版本管理

发布名称格式：

```text
Pi歌词生产台-Windows-x64-内部试用版-<version>-<short_commit>.zip
```

每个发布必须包含：

- release version、Git commit、构建时间和运行时版本；
- SHA-256 校验文件；
- 无 Key 基础包；
- 单独生成、受控分发的配置版包；
- Windows 验收记录；
- 已知问题、反馈方式和 Key 撤销负责人。

代码按阶段提交，至少保留：设计 Spec、Windows 启动与配置、运行时构建、应用环境覆盖、自动化验证、真实 Windows 验收记录六个回滚点。任何 Key、配置版压缩包和生产 Case 数据都不得进入 Git。

## 14. 当前已知限制

- 当前完整 Python 回归测试仍存在与 Agent Loop v2 迁移有关的失败，必须在试用说明中公开；
- Agent Loop v2 的平台 Extension、真实渐进式 Skill 工具循环和证据联合谓词尚未完整接入；
- 当前可试用模板只有 `mountain-song/v1`；
- 共享客户端 Key 可被提取，只适合短期内部试用；
- Windows 便携包需要单独构建和真实验收，不能用 macOS 本机运行结果替代；
- Lite 仍是本机单用户应用，不提供服务端鉴权、多用户并发或集中权限管理。

