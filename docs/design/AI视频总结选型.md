# VideoDw 视频总结开源项目选型

本文保留 2026 年 12 月 16 日基于 VideoDw 1.0.0 所做的调研和兼容性试验。1.1.0 已在现有下载队列和桌面窗口内实现总结、知识库与问答，直接接入 OpenAI 兼容服务或本机 Codex CLI。运行时无需另装下列开源项目。实际配置和使用范围见 [使用说明](../使用说明.txt)，导出效果见 [笔记示例](../examples/影墨笔记示例.pdf)。

## 推荐结论

首选 [Summarize](https://github.com/steipete/summarize) 做接入验证。它支持命令行调用和自定义模型服务，能接收已经下载好的本地文件。对 VideoDw 来说，下载器继续处理 YouTube、X、抖音和哔哩哔哩，能避免第二套程序重新解析网站或再次下载视频。

| 项目 | 已核对的能力 | 对本项目的取舍 |
| --- | --- | --- |
| [Summarize v0.29.1](https://github.com/steipete/summarize/releases/tag/v0.29.1) · MIT | [可调用 Codex CLI 等本机工具](https://github.com/steipete/summarize/blob/main/docs/cli.md)，[支持自定义 OpenAI 兼容地址](https://github.com/steipete/summarize/blob/main/docs/llm.md)，可处理[音视频和远程转写](https://github.com/steipete/summarize/blob/main/docs/media.md)。 | 三种接入方式都适合验证。Windows 通过 npm 运行需要 [Node.js 24 或更高版本](https://github.com/steipete/summarize/blob/main/docs/install.md)，正式版可将它作为可选工具。 |
| [BiliNote](https://github.com/JefferyHcool/BiliNote) · MIT | 支持本地文件、B 站、YouTube、抖音等，提供带图笔记、时间跳转和问答。[源码中可见图文消息构造](https://github.com/JefferyHcool/BiliNote/blob/master/backend/app/gpt/universal_gpt.py)和[云端转写调用](https://github.com/JefferyHcool/BiliNote/blob/master/backend/app/transcriber/groq.py)。有 [Windows 安装包](https://github.com/JefferyHcool/BiliNote/releases/tag/v2.4.5)。 | 适合参考如何把操作画面、字幕和章节组织在一起。原生平台列表未列出 X，可以先用 VideoDw 下载再导入。未核实直接调用 Codex CLI 的内置选项。 |
| [VSummary](https://github.com/alpha03123/vsummary) · Apache-2.0 | 章节跳转、知识卡片、思维导图和跨视频问答。[部署文档](https://github.com/alpha03123/vsummary/blob/main/docs/installation.md)列出 OpenAI 兼容配置和阿里云百炼转写。 | 适合后续扩展课程资料库。引入整套服务会增加数据库和部署依赖，云端转写也需单独配置。 |

## 三种入口如何区分

| 用户已有的服务 | VideoDw 建议提供的字段或动作 |
| --- | --- |
| 本机程序已提供 HTTP 接口 | 填入程序实际显示的 Base URL、模型 ID、认证方式，单独保存为一个配置。服务监听本机地址也可能把请求发往云端。 |
| 直接调用本机终端程序 | 选择程序及模型，使用受支持的 CLI 调用方式。以 Codex 为例，Summarize 的普通文本调用[默认隔离用户配置](https://github.com/steipete/summarize/blob/main/docs/cli.md#L212)，可能不会继承终端设置的中转地址。 |
| 第三方中转 | 为每个服务单独保存 HTTPS Base URL、模型名和对应密钥，分别测试 Chat Completions、Responses、转写及图像输入。自定义域名并不保证每种接口都可用。 |

建议让用户选择每次任务的服务。转写和总结可以分别指定供应商，失败时提示缺失的能力，避免未经确认将同一份内容改发给其他服务。密钥只在应用设置里填写，避免出现在聊天、命令行参数、日志和笔记中。

## Windows 兼容性试验

在独立测试目录使用 Node.js 24.14.1 和真实的 `@steipete/summarize@0.29.1`。使用本机模拟的 OpenAI 服务、没有登录凭据的 Codex 替身程序、合成视频及人工编写的中文字幕。没有访问用户的 API、账户或私人视频。下表验证的是程序如何调用接口和读取结果，未评估真实模型的理解质量和成本。

| 测试内容 | 观察结果 |
| --- | --- |
| 本机兼容地址 | 使用配置的前缀发往 `/chat/completions`，收到模拟摘要。 |
| 第三方中转和自定义模型名 | 模拟网关收到原样的自定义模型名，可以切换到独立的 `/responses` 请求。两种调用都能解析规范的流式回复。 |
| 直接调用 Codex CLI | 模拟程序收到 `exec`、摘要提示词和隔离配置参数，结果成功返回。真实 CLI 登录与权限未测。 |
| 无字幕 MP4 | 5 秒合成素材走 `/audio/transcriptions` 再走文字总结。模拟服务器收到完整 MP4，不能假定工具总会在本机剥离画面。 |
| 仅音轨转写再调用 CLI | 提前提取 16 kHz 单声道 MP3 后，转写请求只含音频文件和必要字段，模拟 CLI 收到转写文本。这个样本的请求体从 137,686 字节降到 30,987 字节。 |
| SRT 原文件 | 该版本的本机 CLI 在调用模型前拒绝了 `application/x-subrip`，两种后端表现一致。 |
| 保留时间码的中文文本 | 复用 VideoDw 的 [字幕解析器](../../backend/translator.py)，整理成如“[00:00:03] 导入完成，查看汇总数据”的 UTF-8 文本。API 收到中文和时间码，CLI 替身也收到转写内容。 |

最终八个正向用例均通过，直接传 SRT 的两次失败单独列出。转写模型和地址需要独立验证。该版本常规 OpenAI 转写使用 [whisper-1](https://github.com/steipete/summarize/blob/main/packages/core/src/transcription/whisper/openai.ts)，支持[单独指定转写地址](https://github.com/steipete/summarize/blob/main/packages/core/src/openai/base-url.ts)。本次在 CLI 关闭终端流式展示后，模拟服务仍收到要求流式回复的请求。只支持一次性 JSON 回复的网关需要额外适配。

## 建议的首版流程

1. 在下载记录中增加“AI 总结”，本地文件也可导入。复用现有窗口和任务队列，保留 Taste Skill 视觉风格。
2. 有字幕时只发送带时间码的文字。没有字幕时用现有 FFmpeg 提取音轨，由指定的[在线转写接口](https://developers.openai.com/api/docs/guides/speech-to-text/)生成文字。只有聊天能力的接口无法独自完成语音识别。
3. 教程、演示和无声视频可选择“结合画面”。按场景变化选取关键帧交给[可接收图片的模型](https://developers.openai.com/api/docs/guides/images-vision/)，显示将发送的内容类型。若模型不支持图片，结果应标明仅依据文字。
4. 长视频按时间段处理，再合并去重。产出一段概览、关键结论、带时间码的章节和可导出的 Markdown。只使用源字幕或转写实际出现的时间点。
5. 第一版可直接用现有 Python 后端请求已配置的 API，并将本机 CLI 做成可选入口。这样用户不需要为了使用 HTTP 接口单独安装 Node.js。若直接采用 Summarize 作子进程，则需随附或检测 Node.js 运行时。
