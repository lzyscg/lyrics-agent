# Windows 便携内部试用包验收记录

状态：**尚未通过 Windows x64 真实试用验收；不得作为已验证发布结论。**

本记录对应 Task 8 的发布机制。当前工作环境不是干净的 Windows x64 实机，且没有使用真实的 `OPENCODE_TRIAL_API_KEY` 运行 provider smoke，因此没有“至少一个 delivered Case”的真实证据，也没有可发布的 Windows 包 SHA-256。

## 已完成的静态/机制证据

- `.github/workflows/windows-portable.yml` 在 `windows-2022` 上执行完整 Python、Node、模板扫描和 diff 检查；它构建并审计 no-Key 基础 ZIP，只上传该 ZIP、其 SHA-256、审计报告和 no-provider smoke 证据。
- 手动 `workflow_dispatch` 作业绑定受保护的 `windows-portable-trial` Environment；`OPENCODE_TRIAL_API_KEY` 仅写入短生命周期临时文件，用本地注入生成 configured ZIP，并从含中文和空格的路径解压烟测。
- 无论成功或失败，手动作业均删除临时 Key 文件、configured ZIP、展开目录和临时 Case 数据；configured ZIP、`runtime.env`、Case journal、sessions、thinking 均不上传。
- `packaging/windows/smoke-portable.ps1` 机制上移除系统 Python / Node / Git / Pi PATH，验证 no-Key 包 fail-closed；在 provider 模式验证 health identity、便携标识、manifest commit、锁定的 `opencode/deepseek-v4-flash`、mountain-song/v1、单例复用、安全 stop/restart 和 Case index。
- provider 模式最多创建三个新的公开夹具 Case；每次只写脱敏的状态、Turn 计数/角色、Session 角色、门禁和阻塞码证据。它不写入或伪造任何 Case state；无 delivered Case 时会失败。

## 本地门禁（2026-08-03，macOS 静态/机制环境）

| 门禁 | 状态 | 证据 |
| --- | --- | --- |
| `py_compile app/ launcher/ packaging/windows/` | 通过 | `.venv/bin/python -m py_compile app/*.py launcher/*.py packaging/windows/*.py` 退出 0。 |
| Python 全量 unittest | 通过 | 608 tests，退出 0。 |
| Node 测试 | 通过 | 76 tests，退出 0。 |
| 模板扫描 / `git diff --check` | 通过 | `mountain-song: active`、`young-contemporary: draft`；diff 检查退出 0。 |
| PowerShell Windows 便携烟测 | 未执行 | 当前不是 Windows x64；不能声称通过。 |

## 真实验收前的未解决项

1. 在干净 Windows x64 实机（无系统 Python、Node、Git、Pi 依赖）运行 no-Key 基础包，确认它 fail-closed。
2. 由受控 Environment 的负责人提供有归属、额度、过期时间和撤销流程的试用 Key，运行手动 provider smoke。
3. 留存受审计基础包 SHA-256、commit、Windows 版本、Pi 版本、锁定模型、每次 Case 的状态/Turn/Session/门禁证据，并确认至少一例真实 `delivered`。
4. 配置包 checksum 只能通过受控渠道单独发送；configured ZIP、Key、Case journal、sessions、thinking 不得作为 CI artifact 或 Git 内容保留。

## 已知 Agent Loop v2 限制

- Lite 仍是本机单用户体验版，不含鉴权、远程部署或多用户并发保证。
- 真实模型输出可能触发协议或硬门失败；系统会进入 `waiting_human` 或失败闭环，不能把模型自述“通过”当成交付。
- v2 的总控语义裁决与交付门禁已有机制覆盖，但真实 Provider 可靠性、额度、网络抖动和完整恢复链仍须以本次 Windows 实机 Case 证据验证。
