# Windows x64 源码构建

这个分支是 `Pi 歌曲生产对话泳道 Lite` 的源码分支，仓库根目录就是 Lite 项目根目录。
Windows 端请在本机完成构建；macOS 生成的便携包不作为 Windows 验收依据。

## 1. 拉取源码

在 Windows PowerShell 中执行：

```powershell
git clone --branch windows-source-build https://github.com/lzyscg/lyrics-agent.git
Set-Location lyrics-agent
```

构建机需要 Windows x64、PowerShell、Git 和可访问锁定下载地址的网络。构建脚本会
下载并校验包内 Python、Node、PortableGit、Pi 及 Python 依赖，不使用本机已有的
Python/Node 运行时。

## 2. 构建 no-Key 基础包

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File .\packaging\windows\build-portable.ps1 `
  -ReleaseVersion win-local
```

成功后，ZIP 会写入 `dist\`。构建出的基础包不含 API Key，构建脚本会输出归档路径、
Git commit 和 SHA-256。构建失败时请保留 PowerShell 的第一处错误，不要继续分发半成品。

## 3. 可选：为内部试用注入 Key

不要把 Key 写入仓库、命令行、日志或 ZIP。将 Key 单独保存为只含一行内容的 UTF-8
文件，再在仓库外执行：

```powershell
python .\packaging\windows\inject_trial_config.py `
  .\dist\<基础包>.zip `
  .\dist\<配置包>.zip `
  C:\private\trial-key.txt
```

配置包只在受控的 Windows 机器上使用；`runtime.env` 和 Case 运行数据不应提交 GitHub。

## 4. 构建前检查

源码测试（可选，但建议在构建前执行）：

```powershell
python -m py_compile app\*.py
python -m unittest discover -s tests -q
node --test tests\*.cjs
```

构建分支必须保持 Git 工作区干净。`dist\`、运行时目录和本机配置已被 `.gitignore`
排除，不能通过 `git add -A` 把它们提交进去。
