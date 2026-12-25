# 轻存 Android 版第三方软件说明

LiteSave 自有源代码按项目根目录的 MIT 许可证发布。第三方组件继续适用各自许可证。本应用仅处理用户有权获取或转换的素材。没有自有的去水印服务。

## 多媒体与脚本运行环境

- 下载解析使用 yt-dlp 2026.12.12 与 yt-dlp-ejs 0.9.0。源码见 https://github.com/yt-dlp/yt-dlp 与 https://github.com/yt-dlp/ejs
- Android 原生运行包来自 io.github.junkfood02.youtubedl-android 0.18.1 的 library 与 ffmpeg 分发包。仅提取独立程序及其运行库。上游见 https://github.com/yausername/youtubedl-android 和 https://github.com/JunkFood02/youtubedl-android
- FFmpeg、FFprobe、编码器与随附组件保留上游许可，包括 GPL。源码见 https://ffmpeg.org 和 https://github.com/termux/termux-packages 。构建使用的包、版本、下载地址和校验值记录在 android/native.py 中。为 16 KB 页设备重新编译了 libwebp 1.6.0，其许可及专利声明随包提供。
- Python、QuickJS、PyCryptodome、Mutagen、certifi、requests、urllib3、idna、charset-normalizer 和 websockets 保留各自许可。界面使用 React、Lucide、Nunito 与霞鹜 975 圆体。
- 本机转写使用 whisper.cpp b5907（https://github.com/ggml-org/whisper.cpp）、OpenAI Whisper small 量化模型和 Silero VAD。各自 MIT 声明随包附带，模型来源及校验值记录于 src-tauri/resources/components.json。Whisper 主模型仅在用户主动选择下载安装或导入后使用。
- 二维码识别使用 ZXing Core 3.5.3，版权归 ZXing authors，Apache License 2.0。项目见 https://github.com/zxing/zxing 。许可文本见安装包 assets/licenses/Tauri-Apache-2.0.txt。
- 许可文本可在安装包内 assets/licenses 目录查阅。应用不会自动更新或加载在线脚本。
