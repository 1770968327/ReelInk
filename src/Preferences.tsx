import { useLayoutEffect, useState } from 'react'
import { defaults as appearanceDefaults, useAppearancePreview } from './typography'
import { AppearancePanel } from './Appearance'
import { WallpaperPanel, useWallpaper } from './Wallpapers'
import { BrandIcon } from './Brand'
import { PhonePanel } from './Phone'
import { Components } from './Components'
import { Image, Package, Palette, SlidersHorizontal, Smartphone } from 'lucide-react'
import {
  basename,
  defaults,
  formats,
  languages,
  message,
  type Format,
  type Settings,
  type Translation,
  type Versions,
} from './model'
import { Checkbox, Dialog, Icon, MediaFields, Select, Switch } from './control'
import { call, chooseCookies } from './api'

export function Directory({ path, choose }: { path: string; choose: () => void }) {
  return (
    <div className="destination">
      <label className="label" htmlFor="destination">
        保存位置
      </label>
      <button
        id="destination"
        type="button"
        className="directory"
        title={path || '选择文件夹'}
        onClick={choose}
      >
        <Icon name="folder" size={18} />
        <span>{path || '下载文件夹 / LiteSave'}</span>
        <span className="change">更改</span>
      </button>
    </div>
  )
}

export function Translate({ value, set }: { value?: Translation; set: (v?: Translation) => void }) {
  const [models, update] = useState<string[]>(value ? [value.model] : [])
  const [error, fail] = useState('')
  const [loading, busy] = useState(false)
  async function load() {
    fail('')
    busy(true)
    try {
      const items = await call<string[]>('models')
      if (!items.length) throw Error('未找到可用的本地文本模型。请先在 Ollama 中安装模型。')
      update(items)
      set({ model: items[0], language: 'zh-Hans', bilingual: false })
    } catch (err) {
      fail(message(err))
    } finally {
      busy(false)
    }
  }
  return (
    <div className="translate">
      <Checkbox
        checked={!!value}
        set={(v) => {
          if (v) void load()
          else set(undefined)
        }}
        disabled={loading}
      >
        {loading ? '正在查找模型…' : '使用本机 Ollama 翻译字幕'}
      </Checkbox>
      {error && <p className="error-line">{error}</p>}
      {value && (
        <>
          <div className="field-pair">
            <Select
              up
              label="本地模型"
              value={value.model}
              options={models.map((v) => ({ value: v, label: v }))}
              change={(model) => set({ ...value, model })}
            />
            <Select
              up
              label="翻译为"
              value={value.language}
              options={Object.keys(languages).map((v) => ({ value: v, label: languages[v] }))}
              change={(language) => set({ ...value, language })}
            />
          </div>
          <Checkbox checked={value.bilingual} set={(bilingual) => set({ ...value, bilingual })}>
            同时显示原文
          </Checkbox>
        </>
      )}
    </div>
  )
}

function Engine({ initial, reload }: { initial: Versions; reload: () => Promise<void> }) {
  const [versions, change] = useState(initial)
  const [busy, work] = useState('')
  const [info, say] = useState(initial.warning || '')
  async function run(action: 'check' | 'install' | 'reset') {
    work(action)
    say('')
    try {
      const data = await call<Versions>(action, action === 'install' ? { version: versions.latest } : {})
      change(data)
      if (action === 'check') say(data.available ? '可更新到 ' + data.latest : '已是最新稳定版。')
      else {
        say('新任务将使用 ' + data.current + ' 版引擎。')
        await reload()
      }
    } catch (err) {
      say(message(err))
    } finally {
      work('')
    }
  }
  return (
    <div className="engine-settings">
      <div className="setting-line">
        <div>
          <strong>下载引擎</strong>
          <p>
            yt-dlp {versions.current || '桌面版'}
            {versions.external ? ' · 已更新' : ' · 内置版本'}
          </p>
        </div>
        <div className="inline">
          {versions.external && (
            <button className="text-button" disabled={!!busy} onClick={() => run('reset')}>
              恢复内置
            </button>
          )}
          <button
            className="btn btn--secondary btn--sm"
            disabled={!!busy}
            onClick={() => run(versions.available ? 'install' : 'check')}
          >
            <Icon name="refresh-cw" size={15} className={busy ? 'spin' : ''} />
            {busy
              ? busy === 'check'
                ? '正在检查…'
                : '正在切换…'
              : versions.available
                ? '安装更新'
                : '检查更新'}
          </button>
        </div>
      </div>
      {info && (
        <p className="notice" role="status">
          {info}
        </p>
      )}
    </div>
  )
}

export type PreferenceTab = 'download' | 'appearance' | 'parts' | 'phone' | 'wallpaper'

export function Preferences({
  initialTab = 'download',
  indicate,
  settings,
  cookie,
  versions,
  close,
  save,
  refresh,
  ai,
}: {
  initialTab?: PreferenceTab
  indicate: (on: boolean) => void
  settings: Settings
  cookie: string
  versions: Versions
  close: () => void
  save: (patch: Settings, cookie: string) => Promise<void>
  refresh: () => Promise<void>
  ai: () => void
}) {
  const [info, about] = useState(false)
  const look = useAppearancePreview()
  const wall = useWallpaper()
  const [processing, setProcessing] = useState(false)
  useLayoutEffect(() => wall.discard, [wall.discard])
  const [tab, customize] = useState<PreferenceTab>(initialTab)
  const appearance = tab === 'appearance'
  const wallpaper = tab === 'wallpaper'
  const [startingSettings] = useState(settings)
  const [draft, set] = useState(settings)
  const [file, choose] = useState(cookie)
  const [error, fail] = useState('')
  const [pending, work] = useState(false)
  const patch = (p: Partial<Settings>) => set({ ...draft, ...p })
  async function submit() {
    work(true)
    try {
      if (draft !== startingSettings || cookie !== file) await save(draft, file)
      await wall.commit()
      look.commit()
      close()
    } catch (e) {
      fail(message(e))
    } finally {
      work(false)
    }
  }
  async function cookies() {
    try {
      const c = await chooseCookies()
      if (c) choose(c)
    } catch (e) {
      fail(message(e))
    }
  }
  if (info) return <About close={() => about(false)} />
  return (
    <Dialog
      title="设置"
      close={() => !pending && close()}
      large
      headingActions={
        <div className="prefs-tabs" role="group" aria-label="设置页面">
          <button type="button" aria-pressed={tab === 'download'} onClick={() => customize('download')}>
            <SlidersHorizontal size={15} aria-hidden="true" />
            下载
          </button>
          <button type="button" aria-pressed={appearance} onClick={() => customize('appearance')}>
            <Palette size={15} aria-hidden="true" />
            外观
          </button>
          <button type="button" aria-pressed={tab === 'parts'} onClick={() => customize('parts')}>
            <Package size={15} aria-hidden="true" />
            组件
          </button>
          <button type="button" aria-pressed={tab === 'phone'} onClick={() => customize('phone')}>
            <Smartphone size={15} aria-hidden="true" />
            手机
          </button>
          <button type="button" aria-pressed={wallpaper} onClick={() => customize('wallpaper')}>
            <Image size={15} aria-hidden="true" />
            壁纸
          </button>
        </div>
      }
    >
      {tab === 'phone' ? (
        <PhonePanel indicate={indicate} />
      ) : tab === 'parts' ? (
        <Components />
      ) : appearance ? (
        <AppearancePanel value={look.draft} change={look.preview} disabled={pending} />
      ) : wallpaper ? (
        <WallpaperPanel theme={look.preview} busy={processing || pending} processing={setProcessing} />
      ) : (
        <div className="prefs settings-scroll">
          <MediaFields
            settings={draft}
            available={Object.keys(formats) as Format[]}
            change={patch}
            local={false}
          />
          <div className="setting-line">
            <div>
              <strong>同时下载</strong>
              <p>其他任务会按添加顺序排队。</p>
            </div>
            <Select
              compact
              label="同时下载任务数"
              value={String(draft.concurrency)}
              change={(n) => patch({ concurrency: Number(n) })}
              options={['1', '2', '3', '4'].map((n) => ({ value: n, label: n + ' 个任务' }))}
            />
          </div>
          <div className="setting-line">
            <div>
              <strong>附加文件</strong>
              <p>适用于视频与音频任务。</p>
            </div>
            <div className="inline">
              <Checkbox checked={draft.cover} set={(v) => patch({ cover: v })}>
                封面
              </Checkbox>
              <Checkbox checked={draft.subtitles} set={(v) => patch({ subtitles: v })}>
                字幕
              </Checkbox>
            </div>
          </div>
          <div className="setting-line">
            <div>
              <strong>识别剪贴板链接</strong>
              <p>回到窗口时识别四个平台的链接，只在输入框为空时填入。</p>
            </div>
            <Switch label="识别剪贴板链接" on={draft.clipboard} set={(v) => patch({ clipboard: v })} />
          </div>
          <div className="setting-line">
            <div>
              <strong>登录凭据（可选）</strong>
              <p>
                {file
                  ? basename(file) + ' · 仅本次运行时用于新启动和重试的任务。'
                  : '可选用自己的 Netscape 格式 Cookie 文件。程序不会读取浏览器。'}
              </p>
            </div>
            <button className="text-button" onClick={() => (file ? choose('') : void cookies())}>
              <Icon name={file ? 'x' : 'file-up'} size={16} />
              {file ? '取消使用' : '选择文件'}
            </button>
          </div>
          <Engine initial={versions} reload={refresh} />
          <div className="prefs-links">
            <button type="button" className="text-button about-link" onClick={ai}>
              AI 服务与总结偏好 <Icon name="chevron-right" size={15} />
            </button>
            <button className="text-button about-link" onClick={() => about(true)}>
              关于轻存与开源许可
              <Icon name="chevron-right" size={15} />
            </button>
          </div>
        </div>
      )}
      {error && (
        <p className="error-line" role="alert">
          {error}
        </p>
      )}
      <div className="dialog-foot">
        {tab === 'phone' || tab === 'parts' ? (
          <span className="reset part-tip">{tab === 'phone' ? '连接操作即时生效' : '组件操作即时生效'}</span>
        ) : wallpaper ? (
          <button type="button" className="text-button reset" onClick={() => wall.adjust()}>
            恢复默认参数
          </button>
        ) : (
          <button
            type="button"
            className="text-button reset"
            onClick={() => {
              if (appearance) look.preview(appearanceDefaults)
              else {
                set({ ...defaults, directory: settings.directory })
                choose('')
              }
            }}
          >
            {appearance ? '恢复默认外观' : '恢复默认选项'}
          </button>
        )}
        <button type="button" className="btn btn--secondary" disabled={pending} onClick={close}>
          取消
        </button>
        <button type="button" className="btn btn--primary" disabled={pending || processing} onClick={submit}>
          保存设置
        </button>
      </div>
    </Dialog>
  )
}

function About({ close }: { close: () => void }) {
  return (
    <Dialog title="关于轻存 LiteSave" close={close} large>
      <div className="about settings-scroll">
        <div className="inline">
          <BrandIcon />
          <strong className="signature">轻存</strong>
          <strong>LiteSave</strong>
          <span>2.1.2 · Windows x64</span>
        </div>
        <p>
          只下载你有权保存的内容，并遵守平台规则。程序会排除明确标注带水印的视频源，无法判断每一帧中的水印，也不会擦除作者署名。
        </p>
        <p>
          任务与设置保存在本机。解析和下载会连接对应平台，检查引擎更新时访问 PyPI，首次安装组件时会访问 GitHub
          或 Hugging Face。字幕翻译需要本机 Ollama 和本地模型。
        </p>
        <p>
          使用 AI
          总结和问答时，会将所需文本、选用的音频或关键画面发送给你指定的服务。自动总结默认关闭。普通网站不使用登录凭据。
        </p>
        <p>
          界面使用 shadcn/ui、Tailwind CSS、Motion 和 Lucide。圆体使用霞鹜 975 圆体和 Nunito，另提供 Noto
          Serif SC、Noto Sans SC、Geist 和系统字体。
        </p>
        <p>桌面端采用 Tauri、Rust、React、Python、yt-dlp、FFmpeg、Whisper 和 Deno。</p>
        <p>轻存自有代码采用 MIT 许可，全文见程序目录的 LICENSE。第三方组件与素材的许可见 licenses 文件夹。</p>
      </div>
    </Dialog>
  )
}
