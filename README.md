# Pi 歌词生产台 Windows 便携运行版

本仓库用于分发给生产人员的 Windows x64 一键运行包，不是源码仓库。

## 下载与启动

1. 打开本仓库的 [Releases](https://github.com/lzyscg/lyrics-agent/releases)。
2. 下载最新修正版 `Pi-Lyrics-Station-Windows-x64-internal-v9.zip`（或同 SHA 的固定名包）。
3. 解压到本地路径（支持中文和空格路径）；压缩包内的目录名为 `PiLyrics`。
4. 双击 `PiLyrics\\启动生产台.cmd`。
5. 首次使用双击 `PiLyrics\\修改模型配置.cmd`，填写生产环境的 OpenCode API Key。

停止服务请双击 `PiLyrics\\停止生产台.cmd`。详细说明在压缩包内的 `交付说明-请先阅读.md` 和 `使用说明-Windows.md`。

## 当前包边界

- Windows x64 内部试用候选包；内置 Python、Node、Git、Pi、山歌模板、Skills 和启动脚本。
- 默认供应商为 `opencode`，默认模型为 `deepseek-v4-flash`。
- 压缩包不含 API Key、Case 运行数据或个人会话。
- 当前仍需要在目标 Windows 机器上完成真实 Provider smoke 和至少一个 `delivered` Case 验收，不能把它当作正式发布版。
- v7 包 SHA-256：`424a22f7b2ecd0cd3131ca586dcd37919028101f4958d945ec3932eb1920f111`。

源码和开发材料不放在本仓库主分支；本仓库的主分支只保留分发说明和校验值，运行包通过 GitHub Release 提供。