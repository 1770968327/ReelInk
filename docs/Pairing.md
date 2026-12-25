# 轻存安装与配对

**Android 1.3.1 · Windows 2.1.2**　手机可以独立下载和转换。需要让电脑处理任务、传文件或使用电脑 AI 时，再进行配对。

[双端合包](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Windows-2.1.2-Android-1.3.1.zip) · [全部下载和校验文件](https://github.com/1770968327/ReelInk/releases/tag/v2.1.2)

## 1. 安装应用

使用合包时，先完整解压。把 APK 传到安卓手机打开，在电脑上双击 EXE。使用单独下载的安装包时，按下表选择对应的文件。

| 设备 | 文件和操作 |
| --- | --- |
| 普通安卓手机 | 需要 Android 10 及以上的 64 位系统。下载 [ARM64 APK](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Android-1.3.1-arm64-v8a.apk)，打开「下载」中的文件并按提示安装。 |
| x86_64 平板或模拟器 | 选择 [x86_64 APK](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Android-1.3.1-x86_64.apk)，不要与 ARM64 版混装。 |
| Windows 10 / 11 x64 | 运行 [安装程序](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-setup.exe)。也可将 [便携版](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-portable.zip) 完整解压到可写目录，打开 `LiteSave.exe`。 |

- **安卓安装提示**　仅从项目发布页获取安装包。系统若提示安装来源受限，核对文件后，仅为打开 APK 的浏览器或文件管理器允许此次安装，完成后可关闭该权限。首次启动会展开本机组件，请留出可用空间。
- **从影墨升级**　手机用同一签名的新版覆盖安装。卸载会清除应用内任务、笔记和设置。新导出的文件归入 LiteSave，旧媒体保留在原目录。电脑升级前退出旧版，备份个人数据。安装版沿用原应用数据目录，旧版快捷方式可能仍指向旧程序。请启动 LiteSave.exe，避免两版同时运行。便携版的 `data` 和 `downloads` 在原程序旁，新目录不会自动读取它们。
- **核对文件**　Windows 程序未做代码签名。可用 PowerShell 的 `Get-FileHash -Algorithm SHA256 -LiteralPath .\LiteSave-2.1.2-x64-setup.exe` 对照合包内的 `SHA256SUMS.txt`。单独下载安装包时，请对照 [GitHub 清单](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/SHA256SUMS.txt)。Android APK 的[签名证书指纹](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/signer.txt)另附，证书指纹与文件摘要用途不同。

**先试一次本机下载。** 手机右上角保持「本机」，粘贴你有权下载的链接，点「解析链接」，核对视频、格式和画质，点「下载到手机」。视频默认保存在 `Movies/LiteSave`。系统分享菜单也可以把链接发送给轻存。只用手机可到这里结束。

## 2. 在电脑上生成配对码

1. 两台设备接入同一可信局域网。电脑可以插网线，手机连接同一路由器的 Wi-Fi。避免使用限制设备互访的访客网络。
2. 打开电脑轻存的「设置 → 手机」。选择手机能访问的电脑 IPv4 地址，端口默认 `24682`。有多块网卡时，先点「刷新地址」，选择当前连接的网卡。
3. 打开「手机连接」开关，点「生成配对码」。保持窗口开启。二维码两分钟内有效，只能使用一次。

<p align="center">
  <img src="screenshots/windows-network.png" width="48%" alt="开关关闭时选择电脑网络地址和端口"/>
  <img src="screenshots/windows-invite.png" width="48%" alt="开启手机连接后可生成配对码"/>
</p>

## 3. 在手机上申请连接

打开轻存右上角的「本机」，点「连接电脑」。以下三种方式任选其一。

- **扫码**　点「扫描配对二维码」，允许使用相机，扫描自己电脑上生成的二维码。
- **从相册识别**　不方便用相机时，把二维码截图安全地传到自己的手机，点「从相册识别」并选择图片。使用后删除截图。
- **粘贴配对码**　电脑点「复制配对码」，将完整内容传到自己的手机，在轻存中粘贴，点「申请配对」。请勿公开配对码、二维码或截图。

<p align="center">
  <img src="screenshots/android-device.png" width="31%" alt="右上角本机菜单中的连接电脑入口"/>
  <img src="screenshots/android-pair.png" width="31%" alt="扫描、相册识别和粘贴配对码三个入口"/>
  <img src="screenshots/android-check.png" width="31%" alt="申请后手机显示六位核对数字，等待电脑确认"/>
</p>

## 4. 确认是自己的设备

手机出现「核对数字」后，请在 90 秒内比较两端的六位数字。**数字仅供核对，不能用来申请配对。** 确认设备和数字都正确，再在电脑点「允许配对」。不一致或没有发起过申请时点「拒绝」。

<p align="center">
  <img src="screenshots/windows-approve.png" width="47%" alt="电脑显示相同的六位数字和允许配对按钮"/>
  <img src="screenshots/android-connected.png" width="23%" alt="手机顶部显示已连接，按钮变为在电脑上解析"/>
  <img src="screenshots/android-transfer.png" width="23%" alt="在电脑模式的互传页发送手机素材"/>
</p>

上图的数字和地址来自测试环境，请以自己设备的显示为准。手机顶部显示「已连接」，主按钮变成「在电脑上解析」，就可以提交电脑任务了。

| 想做什么 | 在手机上的操作 | 结果在哪里 |
| --- | --- | --- |
| 让电脑下载 | 「电脑 → 下载」粘贴链接，点「在电脑上解析」，确认后点「下载到电脑」 | 电脑当前保存目录 |
| 把成品带回手机 | 「电脑历史」打开已完成任务，点「保存到手机」 | 手机媒体库，电脑原文件保留 |
| 发送手机素材 | 「互传 → 发送到电脑」选择文件 | 电脑保存目录下的「手机接收」 |
| 恢复手机独立使用 | 右上角「电脑 → 本机」 | 已提交的电脑任务继续执行 |

## 5. 单独开启电脑 AI（可选）

首次配对只开放任务和文件。仅当你愿意让这台手机使用电脑账户额度、读取和编辑电脑知识库时，再开启 AI。

1. 电脑打开「AI 总结 → AI 设置」，配置并分配服务。可选兼容 OpenAI 的接口、第三方中转或电脑已登录的 Codex CLI。
2. 回到「设置 → 手机」，在对应设备旁点「开启 AI → 确认授权」。手机无需复制电脑的密钥。请求使用电脑所选服务，可能计费。
3. 手机切到「电脑 → AI 总结」，选择素材和总结服务，点「在电脑上总结」。打开生成的笔记，点「保存到本机知识库」即可离线阅读。

<p align="center">
  <img src="screenshots/windows-access.png" width="47%" alt="已配对设备旁的开启 AI 按钮"/>
  <img src="screenshots/android-desktop-ai.png" width="23%" alt="选择电脑任务和服务后提交总结"/>
  <img src="screenshots/android-reader.png" width="23%" alt="把电脑笔记保存到手机知识库"/>
</p>

只在手机上做总结时，切回「本机」，在「我的 → 手机 AI 设置」单独配置服务。手机与电脑不自动共享密钥和 Cookie。

## 连不上时

| 现象 | 先检查 |
| --- | --- |
| 电脑没有「手机」选项 | 确认正在运行 2.1.2。退出旧版后从新目录启动。 |
| 扫码后超时 | 重新生成配对码。检查电脑 IP、手机 Wi-Fi、路由器访客隔离及防火墙对轻存在可信专用网络上的访问权限。 |
| 再次打开电脑后手机显示离线 | 电脑端退出时停止监听。重新打开「手机连接」，手机切到「电脑」。已配对的设备通常无需重新扫码。 |
| 换了网络或电脑地址 | 电脑关闭连接，选新地址后重新开启。手机右上角点「更改电脑地址」，填入新地址和端口，点「验证并连接」。跨网使用双方可互通的自有私人 VPN。 |
| 手机提示「等待电脑授权」 | 在电脑给对应手机单独开启 AI。若显示暂无连接，再检查电脑模型分配。 |

**结束共享**　电脑「设置 → 手机」可以随时关闭 AI 或解除配对。关闭连接会中断传输，已经接收的文件与保存的笔记副本会保留。请勿在路由器上向公网转发连接端口。

[Android 功能与构建说明](https://github.com/1770968327/ReelInk/blob/v2.1.2/android/README.md) · [上版测试记录与已知限制](https://github.com/1770968327/ReelInk/blob/v2.1.0/docs/Android-1.3-QA.md) · [反馈问题](https://github.com/1770968327/ReelInk/issues)
