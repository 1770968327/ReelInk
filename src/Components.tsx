import { useEffect, useState } from 'react'
import { Check, Download, FolderInput, Mic2, MonitorPlay, Puzzle, Trash2, X, Zap } from 'lucide-react'
import { call, chooseFolder, desktop } from './api'
import { message } from './model'
import './components.css'

const components = {
  ffmpeg: { label: 'FFmpeg', Icon: MonitorPlay, detail: '音视频合并、格式转换和画面提取' },
  deno: { label: 'Deno', Icon: Puzzle, detail: 'YouTube 视频解析与下载' },
  speech: { label: 'Whisper', Icon: Mic2, detail: '本机语音转文字，包含多语种模型' },
}
type Component = {
  id: keyof typeof components
  version: string
  installed: boolean
  busy: boolean
  stage: string
  download: number
  size: number
  done: number
  error?: string
}
type Status = { warm: boolean; items: Component[] }
const size = (bytes: number) => (bytes / 1048576).toFixed(1) + ' MiB'
const percent = (part: Component) => Math.min(100, Math.floor((100 * part.done) / part.download))

function useParts(enabled = true) {
  const [status, set] = useState<Status>()
  const [error, fail] = useState('')
  useEffect(() => {
    if (!desktop || !enabled) return
    let closed = false
    let timer = 0
    const update = async () => {
      try {
        const data = await call<Status>('component.list')
        if (!closed && Array.isArray(data?.items)) {
          set(data)
          fail('')
        }
      } catch (e) {
        if (!closed) fail(message(e))
      }
      if (!closed) timer = window.setTimeout(update, 600)
    }
    void update()
    return () => {
      closed = true
      window.clearTimeout(timer)
    }
  }, [enabled])
  return { status, set, error }
}

export function ComponentNotice({ active, open }: { active: boolean; open: () => void }) {
  const { status } = useParts(active)
  const part = status?.items.find((c) => c.busy)
  if (!active || !part) return null
  return (
    <button type="button" className="part-notice" onClick={open} title="管理组件">
      <Download size={15} />
      <span>
        {components[part.id].label} · {part.stage} {part.done > 0 && percent(part) + '%'}
      </span>
      <span>查看</span>
    </button>
  )
}

export function Components() {
  const { status, set, error } = useParts()
  const [issue, fail] = useState('')
  const [remove, ask] = useState('')
  const [pending, lock] = useState(false)
  async function run(part: Component, action: 'install' | 'cancel' | 'remove' | 'import') {
    fail('')
    ask('')
    lock(true)
    try {
      const folder = action === 'import' ? await chooseFolder('选择离线组件或旧版影墨目录') : undefined
      if (action === 'import' && !folder) return
      set(
        await call<Status>('component.' + (action === 'import' ? 'install' : action), {
          id: part.id,
          folder,
        }),
      )
    } catch (e) {
      fail(message(e))
    } finally {
      lock(false)
    }
  }
  return (
    <div className="settings-scroll prefs parts">
      <div className="parts-summary">
        <Zap size={17} aria-hidden />
        <strong>
          {status ? (status.warm ? 'yt-dlp 已预热' : 'yt-dlp 正在准备或使用中') : '正在检查组件…'}
        </strong>
        <span>已占用 {size(status?.items.reduce((n, c) => n + (c.installed ? c.size : 0), 0) ?? 0)}</span>
      </div>
      {status?.items.map((part) => {
        const { label, Icon, detail } = components[part.id]
        const confirmation = remove === part.id
        return (
          <section key={part.id} className="part-item">
            <div className="setting-line">
              <div>
                <strong>
                  <Icon size={16} aria-hidden />
                  {label}
                </strong>
                <p>{detail}</p>
                <p>
                  {part.busy
                    ? part.stage + ' · ' + percent(part) + '%'
                    : part.installed
                      ? '已安装 · ' + size(part.size)
                      : '下载 ' + size(part.download)}{' '}
                  · {part.version}
                </p>
              </div>
              <div className="inline">
                {part.busy ? (
                  <button
                    className="btn btn--sm btn--secondary"
                    disabled={pending}
                    onClick={() => run(part, 'cancel')}
                  >
                    <X size={15} />
                    停止
                  </button>
                ) : part.installed ? (
                  confirmation ? (
                    <>
                      <button className="text-button" onClick={() => ask('')}>
                        取消
                      </button>
                      <button
                        className="btn btn--sm btn--secondary"
                        disabled={pending}
                        onClick={() => run(part, 'remove')}
                      >
                        <Check size={14} />
                        确认移除
                      </button>
                    </>
                  ) : (
                    <button className="text-button" aria-label={'移除 ' + label} onClick={() => ask(part.id)}>
                      <Trash2 size={14} />
                      移除
                    </button>
                  )
                ) : (
                  <>
                    <button
                      className="text-button"
                      title="从本机导入"
                      aria-label={'导入 ' + label}
                      disabled={pending}
                      onClick={() => run(part, 'import')}
                    >
                      <FolderInput size={16} />
                      导入
                    </button>
                    <button
                      className="btn btn--sm btn--secondary"
                      aria-label={'下载 ' + label}
                      disabled={pending}
                      onClick={() => run(part, 'install')}
                    >
                      <Download size={15} />
                      {part.error ? '重试' : '下载'}
                    </button>
                  </>
                )}
              </div>
            </div>
            {part.busy && <progress max={100} value={percent(part)} aria-label={label + ' 进度'} />}
            {part.error && (
              <p className="error-line" role="alert">
                {part.error}
              </p>
            )}
          </section>
        )
      })}
      <p className="part-tip">
        首次使用时自动下载并校验。也可以导入解压后的离线组件包。移除只清理对应组件，保留下载和笔记。
      </p>
      {(issue || error) && (
        <p className="error-line" role="alert">
          {issue || error}
        </p>
      )}
    </div>
  )
}
