import { useState } from 'react'
import {
  Activity,
  History,
  Sparkles,
  Check,
  Cookie,
  Database,
  FileText,
  FolderOpen,
  Info,
  LoaderCircle,
  Moon,
  MonitorSmartphone,
  RefreshCw,
  ShieldCheck,
  Sun,
  Type,
  Trash2,
} from 'lucide-react'
import { call, describeError, type Choices, type Snapshot } from './bridge'
import { Options, Row, Sheet } from './ui'

export type PreferenceSheet = 'font' | 'storage' | 'cookie' | 'engine' | 'notice'

export function Preferences({
  data,
  options,
  save,
  open,
  settings,
  history,
  devices,
}: {
  devices: () => void
  settings: () => void
  history: () => void
  data: Snapshot
  options: Choices
  save: (v: Partial<Choices>) => void
  open: (s: PreferenceSheet) => void
}) {
  return (
    <section className="prefs">
      <div className="section-heading">
        <h1>我的</h1>
        <span className="version">Android {data.build.version}</span>
      </div>
      <h3>外观</h3>
      <div className="card">
        <div className="themes">
          {(['mist', 'graphite'] as const).map((k) => (
            <button
              key={k}
              className={'theme ' + k}
              aria-pressed={options.theme === k}
              onClick={() => save({ theme: k })}
            >
              {k === 'mist' ? <Sun /> : <Moon />}
              {k === 'mist' ? '雾蓝' : '石墨'}
              {options.theme === k && <Check />}
            </button>
          ))}
        </div>
        <Row
          title="界面字号"
          icon={Type}
          body={'霞鹜 975 圆体 · Nunito · ' + options.font + '%'}
          onClick={() => open('font')}
        />
      </div>
      <h3>功能</h3>
      <div className="card">
        <Row
          title="连接电脑"
          body="切换处理设备、扫码配对和管理连接"
          icon={MonitorSmartphone}
          onClick={devices}
        />
        <Row title="手机 AI 设置" body="文字服务、语音转写与画面分析" icon={Sparkles} onClick={settings} />
        <Row title="历史记录" icon={History} onClick={history} />
      </div>
      <h3>下载与存储</h3>
      <div className="card">
        <Row title="保存位置" body="系统媒体库 / LiteSave" icon={FolderOpen} onClick={() => open('storage')} />
        <Row
          title="登录凭据"
          body={data.cookies ? '已加密保存 Cookie' : '可选，仅使用你主动导入的文件'}
          icon={Cookie}
          onClick={() => open('cookie')}
        />
      </div>
      <h3>关于轻存</h3>
      <div className="card">
        <Row
          title="组件自检"
          body={'yt-dlp ' + data.build.engine + ' · ' + data.build.arch}
          icon={Activity}
          onClick={() => open('engine')}
        />
        <Row title="开源许可与使用说明" icon={Info} onClick={() => open('notice')} />
      </div>
    </section>
  )
}
export function PreferenceDialog({
  name,
  data,
  options,
  close,
  save,
  run,
  toast,
}: {
  name: PreferenceSheet
  data: Snapshot
  options: Choices
  close: () => void
  save: (v: Partial<Choices>) => void
  run: (name: string, data?: object) => Promise<unknown>
  toast: (s: string) => void
}) {
  const [busy, wait] = useState(false)
  const [versions, setVersions] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [text, read] = useState('')
  async function inspect() {
    wait(true)
    setError('')
    try {
      setVersions(await call<Record<string, string>>('diagnostic'))
    } catch (e) {
      setError(describeError(e))
    } finally {
      wait(false)
    }
  }
  if (name === 'font')
    return (
      <Options
        title="界面字号"
        value={String(options.font)}
        labels={{ '90': '较小 · 90%', '100': '标准 · 100%', '110': '较大 · 110%', '120': '大号 · 120%' }}
        onChange={(s) => save({ font: Number(s) })}
        close={close}
      />
    )
  if (name === 'storage')
    return (
      <Sheet title="保存位置" close={close}>
        <p className="hint">文件由 Android 媒体库管理，可以在系统相册、音乐或文件管理器中查看。</p>
        {[
          ['视频和字幕', 'Movies'],
          ['音频', 'Music'],
          ['封面', 'Pictures'],
          ['笔记文档', 'Download'],
        ].map(([label, dir]) => (
          <div key={dir} className="fact">
            <span>{label}</span>
            <b>{dir}/LiteSave</b>
          </div>
        ))}
        <p className="hint">只删除记录会保留导出的文件。正在下载的临时文件存放在应用内，取消任务后清理。</p>
      </Sheet>
    )
  if (name === 'cookie')
    return (
      <Sheet title="登录凭据" close={close}>
        <p className="hint">
          仅导入自己的 Netscape 格式 Cookie 文件，大小不超过 1
          MB。内容加密保存在本机，仅在对应站点使用。不会读取浏览器。
        </p>
        <Row
          icon={ShieldCheck}
          title={data.cookies ? '更换 Cookie 文件' : '导入 Cookie 文件'}
          onClick={() =>
            void run('cookies.pick').then((v) => {
              if (v) {
                toast('已加密保存')
                close()
              }
            })
          }
        />
        {data.cookies && (
          <Row
            icon={Trash2}
            danger
            title="清除凭据"
            onClick={() =>
              void run('cookies.clear').then((v) => {
                if (v) {
                  toast('已清除')
                  close()
                }
              })
            }
          />
        )}
      </Sheet>
    )
  if (name === 'engine')
    return (
      <Sheet
        title="组件自检"
        close={close}
        foot={
          <button disabled={busy} className="primary" onClick={inspect}>
            {busy ? <LoaderCircle className="spin" /> : <RefreshCw />}
            {busy ? '正在检查' : '开始自检'}
          </button>
        }
      >
        <p className="hint">离线检查解析、脚本和转码组件。首次启动需要解压运行库，请稍候。</p>
        <div className="fact">
          <span>系统架构</span>
          <b>{data.build.arch}</b>
        </div>
        {Object.entries(versions).map(([key, v]) => (
          <div key={key} className="fact">
            <span>{key === 'engine' ? 'yt-dlp' : key}</span>
            <b>{v}</b>
          </div>
        ))}
        {versions.engine && (
          <p className="success">
            <Check />
            全部组件正常
          </p>
        )}
        {error && <p className="err">{error}</p>}
      </Sheet>
    )
  return (
    <Sheet title="关于轻存" close={close}>
      <p className="hint">轻存 LiteSave · Android {data.build.version}</p>
      <div className="information">
        <Database />
        <p>
          解析和下载会访问相关网站。AI 任务按你的设置将所需素材发送给所选服务。请尊重作品版权与平台使用规则。
        </p>
      </div>
      <div className="information">
        <FileText />
        <p>
          仅选择可用片源，无法保证每个网站或每个视频都有无水印版本。登录、地区限制或站点更新可能影响解析。
        </p>
      </div>
      <pre className="legal">{text}</pre>
      {!text && (
        <button
          className="link"
          onClick={() =>
            call<string>('notice')
              .then(read)
              .catch((e) => toast(describeError(e)))
          }
        >
          第三方软件许可
        </button>
      )}
    </Sheet>
  )
}
