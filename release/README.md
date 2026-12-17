# 影墨 2.0.0 发行文件

打开 [GitHub 发布页](https://github.com/1770968327/ReelInk/releases/tag/v2.0.0) 下载安装版或便携版。下表的本地路径相对于完成打包后的 `release/2.0.0/`。

| 文件 | 本地位置 | 用途 |
| --- | --- | --- |
| [Windows 安装包](https://github.com/1770968327/ReelInk/releases/download/v2.0.0/ReelInk-2.0.0-x64-setup.exe) | `packages/` | 适合安装到当前 Windows 账户 |
| [便携 ZIP](https://github.com/1770968327/ReelInk/releases/download/v2.0.0/ReelInk-2.0.0-x64-portable.zip) | `packages/` | 完整解压后双击 `ReelInk.exe` |
| [离线组件包](https://github.com/1770968327/ReelInk/releases/download/v2.0.0/ReelInk-2.0.0-x64-components.zip) | `offline/` | 可选。解压后在设置的组件页导入 `offline` 文件夹 |
| [源码包](https://github.com/1770968327/ReelInk/releases/download/v2.0.0/ReelInk-2.0.0-source.zip) | `source/` | 包含源码、依赖清单、构建脚本和文档 |
| [SHA-256 清单](https://github.com/1770968327/ReelInk/releases/download/v2.0.0/SHA256SUMS.txt) | `SHA256SUMS.txt` | 发布页按附件名列出哈希。本地构建清单包含子目录及便携主程序 |

本机打包生成的便携版位于 `portable/ReelInk/`。保留主程序旁的 `runtime` 和 `portable.flag`。个人数据和下载的媒体分别保存在 `data`、`downloads` 目录中。更新前请备份这两个目录，分享时请使用干净的安装包或 ZIP。

[返回项目说明](../README.md) · [性能和验收报告](../docs/验收报告-2.0.md)
