# 轻存发行文件

## 联合发行版

[Windows 2.1.2 与 Android 1.3.1](https://github.com/1770968327/ReelInk/releases/tag/v2.1.2) 共用一次发布。可以下载[双端合包](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Windows-2.1.2-Android-1.3.1.zip)，也可以单独下载 [Android 手机 APK](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Android-1.3.1-arm64-v8a.apk)、[Windows 安装版](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-setup.exe) 或[便携版](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-portable.zip)。

合包解压后有 Windows x64 安装程序、手机 ARM64 APK、内嵌截图的 `安装与配对.html`、校验清单、Android 签名证书指纹与许可。可离线打开教程。首次联网按需下载组件，或另行获取 [Windows 离线组件](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-components.zip)。[在线图文教程](../docs/Pairing.md)

开发者完成两个平台的打包后，可在仓库根目录运行 `uv run --no-project tools/joint_release.py`。脚本先核对两端原始清单，再在 `release/2.1.2/joint/` 生成合包和 GitHub 发布用的扁平校验清单。不会自动上传。

下列路径相对于本地构建后的 `release/`。历史版本见[发行记录](https://github.com/1770968327/ReelInk/releases)。

## Android

日常使用直接安装 `android/1.3.1/LiteSave-Android-1.3.1-arm64-v8a.apk`。需要 Android 10 或更新版本的 64 位手机。使用 x86_64 模拟器时选择同目录下的 x86_64 包。旧版无需逐个安装。升级时用相同签名覆盖，重要笔记请先导出。

| 目录 | 功能 |
| --- | --- |
| `android/1.0.0/` | 独立下载与历史 |
| `android/1.1.0/` | 增加转换、AI 笔记和知识库 |
| `android/1.2.0/` | 增加电脑配对与文件互传 |
| `android/1.3.0/` | 增加电脑 AI 和笔记同步 |
| `android/1.3.1/` | 轻存 LiteSave 更名版，沿用安卓包名和签名 |

每个目录分别包含两种架构的 APK、签名证书 SHA-256 指纹 `signer.txt`、该版本的安卓源码 ZIP 和 `SHA256SUMS.txt`。配对说明见[手机使用指南](../android/README.md)。独立模式无需启动电脑。跨版本校验、测试范围及限制见[双模式验收](../docs/Android-1.3-QA.md)。

## Windows 2.1.2

| 相对路径 | 用途 |
| --- | --- |
| `2.1.2/packages/LiteSave-2.1.2-x64-setup.exe` | 安装到当前 Windows 账户 |
| `2.1.2/packages/LiteSave-2.1.2-x64-portable.zip` | 完整解压后双击 LiteSave.exe |
| `2.1.2/portable/LiteSave/LiteSave.exe` | 本机构建后可直接运行的便携版 |
| `2.1.2/offline/LiteSave-2.1.2-x64-components.zip` | 离线组件，在电脑设置中导入解压后的 offline 目录。手机也能从此包导入语音模型 |
| `2.1.2/source/LiteSave-2.1.2-source.zip` | Windows 和 Android 1.3 源码、许可、构建脚本及文档 |
| `2.1.2/SHA256SUMS.txt` | 发行文件及便携版主程序的 SHA-256 |

便携版请保留 `runtime` 和 `portable.flag`。个人数据和媒体默认保存在主程序旁的 `data` 和 `downloads`。升级前请退出并备份。保留旧版的自选媒体目录。对外分发时使用干净的安装包或 ZIP，勿分享个人运行目录。

## 校验

**只下载了一个文件**　将 [GitHub 校验清单](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/SHA256SUMS.txt) 下载到同一目录。用 PowerShell 计算文件的 SHA-256，和清单中同名文件的摘要比较，字母大小写可忽略。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\LiteSave-Android-1.3.1-arm64-v8a.apk
```

当前 Windows 程序未做代码签名，Android APK 使用项目专用签名。[signer.txt](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/signer.txt) 是 APK 签名证书的 SHA-256 指纹。

**批量核对**　使用当前目录对应的清单。GitHub 清单列出所有单独上传的附件，合包内的清单只列出解压文件，本机打包目录下的清单使用各自的目录结构。文件齐全后在 PowerShell 执行，每一项都应为 True。

```powershell
Get-Content -Encoding UTF8 -LiteralPath .\SHA256SUMS.txt | ForEach-Object {
    $expected, $name = $_ -split '  ', 2
    $actual = (Get-FileHash -LiteralPath $name -Algorithm SHA256).Hash
    [pscustomobject]@{ File = $name; Valid = $actual -eq $expected }
}
```

轻存自有代码采用 [MIT 许可](../LICENSE)，第三方许可见 [Windows 说明](../licenses/NOTICE.txt) 和 [Android 说明](../android/NOTICE.md)。

[返回项目说明](../README.md)
