# Windows 便携试用包配置

基础包必须保持 `PI_API_KEY` 为空。不要把 Key 放进 Git、命令行、日志或报告。

在 Git 工作区外创建一个 UTF-8 文本文件，内容只能是一行 Key，然后执行：

```powershell
python packaging/windows/inject_trial_config.py dist/base.zip dist/configured.zip C:\private\trial-key.txt
```

脚本会先审计基础包，在精确的临时目录中替换 `config/runtime.env`，重建 manifest 和 ZIP，再审计配置包。其标准输出只包含文件数、字节数、归档 SHA-256 和是否已配置；脚本会清理临时目录和临时 ZIP，若清理失败会失败退出并仅报告残留路径（不回显 Key）。

可单独审计：

```powershell
python packaging/windows/archive_audit.py dist/base.zip --base
python packaging/windows/archive_audit.py dist/configured.zip --configured
```

审计拒绝 Git/虚拟环境/会话与认证残留、Key 旁路、符号链接、路径穿越、重复成员以及 manifest 不匹配。
