# 轻存 · LiteSave

在手机上收到视频链接，可以直接下载，也可以交给电脑处理。完成后，把视频或 AI 笔记带回手机。

支持 YouTube、X、抖音、哔哩哔哩和部分公开网页。下载、转换、任务记录和知识库都能在本机使用。AI 总结按需启用，服务由你选择。

**影墨 ReelInk 现已更名为轻存 LiteSave。** 原仓库地址和历史版本保留。安卓请直接覆盖安装，电脑请先退出旧版并备份数据。[升级注意事项](docs/Pairing.md#1-安装应用)

**[下载双端合包](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Windows-2.1.2-Android-1.3.1.zip)**　·　**[安装与配对图文教程](docs/Pairing.md)**　·　[全部发行文件](https://github.com/1770968327/ReelInk/releases/tag/v2.1.2)　·　[MIT 许可](LICENSE)

| 设备 | 推荐下载 | 其他选择 |
| --- | --- | --- |
| Android 10 及以上，64 位 | **[Android 1.3.1 手机 APK](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Android-1.3.1-arm64-v8a.apk)** · 58.49 MiB | [x86_64 模拟器或平板](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-Android-1.3.1-x86_64.apk) |
| Windows 10 / 11，x64 | **[Windows 2.1.2 安装版](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-setup.exe)** · 约 34 MiB | [免安装便携版](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-portable.zip) · 约 43 MiB |

双端合包内有 **ARM64 APK、Windows 安装程序和离线图文教程**。只用一台设备，下载对应的单个文件即可。Windows 的 [离线组件](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-x64-components.zip) 可选，联网时可在应用中按需安装。开发者可下载[双端源码](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/LiteSave-2.1.2-source.zip)。

Android APK 已签名，Windows 程序未做代码签名。可按[校验说明](release/README.md#校验)对照 [SHA-256 清单](https://github.com/1770968327/ReelInk/releases/download/v2.1.2/SHA256SUMS.txt)检查文件。ARM64 真机仍待验证。此前 Android 13 纯软件模拟器出现 WebView 异常，详见[更名前的测试记录](docs/Android-1.3-QA.md)。

## 手机端一览

<p align="center">
  <img src="docs/screenshots/android-home.png" width="31%" alt="手机独立下载，粘贴链接后选择格式和画质"/>
  <img src="docs/screenshots/android-desktop-ai.png" width="31%" alt="电脑模式，使用电脑上的 Codex CLI 总结已完成的任务"/>
  <img src="docs/screenshots/android-reader.png" width="31%" alt="在手机上阅读电脑笔记、追问并保存离线副本"/>
</p>

从左到右为本机下载、调用电脑 AI、阅读笔记。截图使用示例数据。点击右上角即可切换本机和电脑。

## 安装与配对

**只用手机**　普通安卓手机打开上方的 ARM64 APK 并按系统提示安装，已有版本可直接覆盖升级。打开轻存，粘贴分享文案或从其他应用分享链接，点「解析链接」，确认格式和画质后下载。下载无需电脑或 AI 密钥。独立总结在「我的 → 手机 AI 设置」配置。

**连接电脑**　请先安装 Windows 2.1.2，或完整解压便携版后运行 `LiteSave.exe`。2.0.x 没有手机连接入口。

1. 手机和电脑接入同一可信局域网。电脑打开「设置 → 手机」，选择局域网 IPv4 地址，开启「手机连接」，点「生成配对码」。
2. 手机点右上角「本机 → 连接电脑 → 扫描配对二维码」。也可以从相册识别，或粘贴电脑复制的完整配对码。
3. 核对两端显示的六位数字。确认一致后在电脑点「允许配对」。手机顶部显示「已连接」即可使用电脑下载、转换和文件互传。
4. 需要电脑的模型和知识库时，在电脑「已配对设备」旁点「开启 AI → 确认授权」。这台手机可以使用电脑账户的额度并读写电脑笔记，请只授权自己的设备。

<p align="center">
  <img src="docs/screenshots/android-device.png" width="31%" alt="第一步，点右上角本机，选择连接电脑"/>
  <img src="docs/screenshots/android-pair.png" width="31%" alt="第二步，扫码、从相册识别或粘贴完整配对码"/>
  <img src="docs/screenshots/android-connected.png" width="31%" alt="第三步，电脑确认后显示已连接，主按钮变为在电脑上解析"/>
</p>

右上角可切回「本机」。电脑模式的文件默认保存在电脑，在手机「电脑历史」打开已完成的任务，点「保存到手机」。退出电脑端后连接会关闭，下次需手动开启，已配对设备会保留。

[查看电脑端逐步截图、授权与连接排查](docs/Pairing.md) · [Android 使用与构建](android/README.md) · [Windows 使用说明](docs/使用说明.txt) · [发行文件](release/README.md) · [文件互传预览](docs/screenshots/android-transfer.png)

## Windows 开始使用

![Windows 全屏壁纸与下载队列，使用示例任务](docs/screenshots/windows-home.png)

在 Windows 10 或 11 的 64 位电脑上，安装版和便携版任选其一。

- **安装版**　双击相应版本的 `LiteSave-版本号-x64-setup.exe`，按向导安装到当前用户账户。完成时可选择创建桌面快捷方式并启动轻存。
- **便携版**　完整解压到可写目录，双击 `LiteSave.exe`。请保留同级的 `runtime` 和 `portable.flag`。便携版升级前请先阅读[数据与备份](#数据与备份)。

[安装向导预览](docs/screenshots/windows-welcome.png) · [选择安装位置](docs/screenshots/windows-directory.png)

1. 粘贴链接、分享文本、BV 或 av 号。多条可换行输入。选择画质、格式和保存位置，按 **Ctrl + Enter**。
2. 在预览列表勾选目标，点 **开始下载**。完成后在任务菜单选择 **抽查画面**，或从 **历史记录** 打开文件。
3. 本地转换可直接拖入视频、音频或字幕。切换到 **AI 总结** 可为已保存的素材生成笔记。

宽窗口可切换[左右布局](docs/screenshots/windows-home.png)和[上下布局](docs/screenshots/windows-stack.png)。窄窗口自动调整。**设置 → 外观** 提供雾蓝、深色石墨、中英文字体和 12–18 px 字号。默认使用霞鹜 975 圆体与 Nunito。按 **Ctrl + L** 定位输入框，**Ctrl + 1 至 5** 切换工作区，**Ctrl + 逗号** 打开设置，**F1** 查看全部快捷键。

**设置 → 壁纸** 可选内置图片或保存在本机的自定义图片。开启「全屏壁纸」后，左侧导航和右侧工作区可以分别调整模糊度、透明度，右侧卡片的底色也能单独调节。拖动时实时预览，点「保存设置」后，雾蓝与深色石墨分别保留参数。[查看壁纸设置](docs/screenshots/windows-wallpaper.png) · [深色效果](docs/screenshots/windows-graphite.png)

便携版换目录后找不到原来的视频时，在「历史记录 → 找回下载」选择旧版轻存目录或下载文件夹。轻存会跳过重复路径，把该目录中的 MP4 和 MP3 加入已完成队列，原文件保留在原位置。

需要 [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)。本机转写还需 Microsoft Visual C++ x64 运行库。Windows 发行文件未经代码签名，可与对应版本的 `SHA256SUMS.txt` 核对。源码包用于开发，运行程序请选择上面的安装版或便携版。

## Windows 组件和预热

Rust 负责 SQLite 任务和设置写入、并发调度、重复检测、中断恢复、进程管理、预热及组件安装。保留内置 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 和隔离 Python 环境，复用平台适配、媒体处理、AI 服务与笔记导出逻辑。两个进程间通过标准输入输出通信，电脑默认不开启手机连接。只有手动打开时，连接服务才在选中的内网地址和端口监听。

程序在后台预热一个解析进程。每个链接都创建独立的 yt-dlp 会话，使用 Cookie 的会话、下载任务和出错的进程会退出。点击更新或恢复引擎后，新解析采用新版本。**设置 → 组件** 可查看预热状态、下载进度及占用，支持提前安装、取消、重试、离线导入与移除。

| 按需组件 | 首次使用场景 | 下载量 | 安装后 |
| --- | --- | ---: | ---: |
| Deno | YouTube 解析与下载 | 42.31 MiB | 96.72 MiB |
| FFmpeg 和 FFprobe | 音视频下载合并、转换、媒体探测或抽帧 | 78.80 MiB | 154.33 MiB |
| Whisper、模型和语音检测 | 本机语音转写 | 190.87 MiB | 193.27 MiB |

只用字幕或文字做总结时，无需本机语音模型。首次获取相应组件会访问 GitHub 或 Hugging Face。下载包和解出的文件均按[版本清单](src-tauri/resources/components.json)检查大小和 SHA-256。多个任务会等待同一份安装。停止一个任务时，其他任务仍可继续使用组件。若要停止共享下载，请在组件页操作。

- **离线安装**　解压对应版本的组件合集，在组件页选择其中的 `offline` 文件夹。也可将该文件夹放在便携版主程序旁，首次使用会优先从中安装。完成后可另行保存离线包。
- **释放空间**　移除组件只清理对应安装文件。用户媒体、历史和笔记会保留。全部装齐约占 530 MiB，精简主要体现在首次安装和只用部分功能时。

![组件管理页，进度和队列为演示数据](docs/screenshots/windows-components.png)

## 批量删除

在 **下载队列、转换队列或历史记录** 点 **批量删除**，勾选记录或点 **全选**，再点 **删除** 确认。全选只包含当前筛选结果中已完成、失败或已取消的任务，包含暂未展开的行。切换筛选条件会清除选择。**清空历史** 会处理所有来源的已结束任务。

默认只删除记录，队列和历史会同步更新。勾选 [**同时删除本地文件**](docs/screenshots/windows-remove.png) 后，轻存会把对应的导出文件、封面和字幕移入 Windows 回收站。转换源文件和 AI 笔记保留。移走媒体后，笔记可能无法播放原视频。发生文件冲突或无法回收时，相关记录会保留并显示提示。

## 数据与备份

便携版使用主程序旁的 `data` 和 `downloads`，安装版将设置与记录存放在 `%LOCALAPPDATA%\app.videodw.desktop`，默认媒体目录为 Windows 下载目录下的 LiteSave。更新前请先完成或暂停任务、退出程序并备份数据。媒体使用绝对路径。请保留自选保存目录、素材与字幕，避免合并或覆盖数据库。密钥依赖当前 Windows 用户。分享时请选择 packages 下的干净发行文件。

## 用自己的 AI 服务总结视频

1. 进入 **AI 总结 → AI 设置 → 服务连接**。本机兼容接口或 HTTPS 中转可选 **Chat Completions** 或 **Responses API**，填写 Base URL、密钥和模型 ID 后保存。例 `http://127.0.0.1:8317/v1` 仅表示本机网关地址格式，端口以自己的服务为准。使用本机 **Codex CLI** 时可留空程序路径让应用查找，使用 CLI 登录时中转地址和密钥也可留空。
2. 在 **模型分配** 选择默认总结与问答服务。仅有文字模型时，可选 **语音转写服务 → 本机转写 · Whisper**。按需安装的 [whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases/tag/b5907) 使用 [Whisper Small 多语言权重](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small-q5_1.bin) 和 [Silero 语音检测](https://huggingface.co/ggml-org/whisper-vad/tree/main)，在本机 CPU 上提取语音文字，不上传音频。可另选在线转写服务和视觉模型。CLI 用于文字总结和问答。
3. 在 **AI 总结** 添加本机素材、选择已完成任务，或从下载预览勾选 **下载后总结**。可选详细笔记、快速摘要、学习提纲和会议纪要。任务运行时请保持程序开启。中途退出的分析需要手动继续。
4. 在 **知识库** 搜索、收藏、编辑标题与个人笔记，查阅摘要、章节、原文、思维导图或问答。点击带时间的原文可定位到可播放的本机视频。可选 2 至 8 篇笔记对照提问，或导出 PDF、Markdown 和 TXT。

**语音 404 排查**　文字服务能返回结果，语音服务仍可能不支持 `/audio/transcriptions`。已失败的无字幕任务可以点 **改用本机转写 → 转写并总结**。只对这一条生效。需固定使用时到模型分配中保存。选择在线语音后，“检查模型”只查列表，“测试转写”会向在线转写接口发 2 秒合成静音，可能计费。只在点击时运行。转写效果受语种、人声和背景噪声影响。

**费用与隐私**　自动总结默认关闭。启用后会对新提交的音视频和字幕下载按设置联网处理。联网分析使用配置的服务，按所选方式发送文本、分段音频或抽帧，可能产生费用。应用不会替你开通模型服务，也不会搜索网页补写视频内容。API 密钥通过当前 Windows 账户加密，笔记、素材路径、问答和下载记录保存在本机，分享时不要附带个人 `data` 目录。详见 [使用说明](docs/使用说明.txt)。

## Windows 功能与限制

- 单次识别最多 200 条链接。可展开支持的 YouTube 播放列表和 B 站分 P，单个列表最多展示前 200 项。支持多视频帖子，队列并发数可设为 1 至 4。
- 其他网站可粘贴公网 HTTP(S) 视频页面或媒体直链。支持范围取决于站点提取器和页面中可访问的媒体。地址通过检查后仍可能因动态播放器、防盗链、登录验证、加密或过期而无法下载。该模式不附带设置中的 Cookie 文件。
- 画质按短边选择，优先满足选择的上限。只有更高档时会提示实际保存画质。选最高画质不会放大原片。4K、音轨和字幕取决于实际可访问的视频源。
- 程序不添加水印，排除明确标有水印的源，同等条件优先选择明确无水印的源。没有标记的来源显示“来源未确认”。不会擦除已嵌入画面的署名、台标、文字或水印，抽查仅供人工判断。
- 任务支持暂停、继续、取消、重试和重开恢复。能否从断点继续取决于源服务器和处理阶段。不要在任务运行时清除输出目录中的 `.videodw` 临时文件。
- 请只保存自己拥有或获准下载的内容，遵守平台规则。直播、DRM、私密或受限内容按来源权限处理。解析规则可能随平台变化，可在设置中手动检查下载引擎更新或恢复内置版本。
- 需要登录时，四个平台可在设置中选择自己的 Netscape 格式 Cookie 文件。授权仅用于本次运行，程序不会扫描浏览器或把该文件及路径写入任务数据库。请妥善保管原文件。剪贴板识别默认关闭。
- 可选的 SRT 翻译使用本机已准备好的 [Ollama](https://ollama.com/) 文本模型，支持双语。此翻译功能只请求 `127.0.0.1:11434`，不自动安装模型。普通下载和转换无需 Ollama。

## 项目目录

按 [Tauri 的项目结构](https://github.com/tauri-apps/tauri-docs/blob/v2/src/content/docs/start/project-structure.mdx) 分离前端与原生代码，Rust 工程遵循 [Cargo 目录约定](https://github.com/rust-lang/cargo/blob/master/doc/book/src/guide/project-layout.md)。根目录保留快速入口和各工具的配置文件，参考 [GitHub 的 README 指南](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes) 和 [gitignore 模板](https://github.com/github/gitignore) 管理说明、缓存和构建产物。

| 路径 | 内容 |
| --- | --- |
| [android](android/) | 原生应用、移动界面、媒体工作进程、签名与模拟器测试 |
| [src-tauri/src/phone](src-tauri/src/phone/) | 局域网配对、任务控制、文件传输与 AI 授权 |
| [src](src/) 和 [public](public/) | React、TypeScript、shadcn/ui、Tailwind CSS 4、Motion、Lucide、主题和字体 |
| [src-tauri/src](src-tauri/src/) | 桌面入口、Rust 核心、任务队列、引擎、组件及通信 |
| [src-tauri/installer](src-tauri/installer/) | Windows 安装和卸载向导的 NSIS 钩子、Rust 界面与雾蓝插画 |
| [src-tauri/resources](src-tauri/resources/) 与 [examples](src-tauri/examples/) | 固定版本的组件清单、复用核心的无窗口测试入口 |
| [backend](backend/) | Python 适配器、平台规则、媒体和 AI 处理 |
| [tests](tests/) 和 [tools/qa](tools/qa/) | 后端用例、成品验收、界面与性能测试。前端单元测试与组件同目录 |
| [tools](tools/) | 运行环境、字体、许可和发行打包脚本 |
| [docs](docs/) 与 [licenses](licenses/) | 操作手册、截图、示例、设计资料、实测原始数据及许可 |
| [release](release/README.md) | 按用途分开存放程序、安装包、离线组件、源码与校验文件 |
| `.build`、`dist`、`src-tauri/target`、`src-tauri/runtime` | 本机缓存、前端输出、编译及运行时暂存，不进入源码包 |

## 许可与反馈

轻存自有代码采用 [MIT 许可证](LICENSE)。第三方组件、字体、品牌图标与示例图片沿用各自的许可，出处和相关文本见 [Windows 许可](licenses/NOTICE.txt) 和 [Android 许可](android/NOTICE.md)。请仅下载有权保存的内容。

遇到问题时可[提交 Issue](https://github.com/1770968327/ReelInk/issues)，附上 Android 或 Windows 系统版本、轻存版本、复现步骤和脱敏的错误提示。请勿上传个人下载记录、Cookie、AI 密钥、数据库或整个便携目录。

## 开发和验收

Windows x64 需要 Node.js 24、npm、Rust stable MSVC、Visual Studio C++ 生成工具、Windows SDK、uv 和 WebView2。在新环境中打开适用于 x64 的 Visual Studio 开发者 PowerShell，运行以下命令。

```powershell
git clone https://github.com/1770968327/ReelInk.git
Set-Location ReelInk
uv venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
npm.cmd ci
cargo fetch --locked --manifest-path src-tauri/Cargo.toml
.venv\Scripts\python.exe -B -X utf8 tools/build_runtime.py --fresh
npm.cmd run desktop
```

制作 Windows 安装包还需要 `i686-pc-windows-msvc` 标准库和本机 Edge 或 Chrome。使用 rustup 的开发环境执行 `rustup target add i686-pc-windows-msvc`。Tauri 打包前自动运行 `src-tauri/installer/build.mjs`，从本地矢量图和字体生成插画，并编译 NSIS 使用的 32 位界面模块。轻存主程序仍为 x64。使用安装包时无需额外安装开发工具。

`npm.cmd run dev` 只预览界面。完整构建会优先从同版本离线包恢复媒体工具，再按需下载和校验缺失的工具，生成测试入口、便携版、NSIS、离线包与源码归档，放入 `release/2.1.2/`。打包不会收集用户工作目录。

```powershell
.venv\Scripts\python.exe -B -X utf8 tools/build_runtime.py --tools-only
cargo build --locked --release --manifest-path src-tauri/Cargo.toml --example reelink_rpc
.venv\Scripts\python.exe -B -X utf8 -m pytest -q
.venv\Scripts\ruff.exe check backend tools tests
npm.cmd test
npm.cmd run test:appearance
cargo fmt --manifest-path src-tauri/Cargo.toml --check
cargo clippy --locked --manifest-path src-tauri/Cargo.toml --all-targets -- -D warnings
npm.cmd run release
.venv\Scripts\python.exe -B -X utf8 tools/qa/verify_phone.py
.venv\Scripts\python.exe -B -X utf8 tools/qa/verify_distribution.py
.venv\Scripts\python.exe -B -X utf8 tools/qa/verify_native.py
```

界面测试需要 Edge 或 Chrome，可用 `CHROMIUM_PATH` 指定浏览器。网络回归和测速为可选项，命令和历史结果见[Windows 2.0 验收报告](docs/验收报告-2.0.md)。
