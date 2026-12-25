import { useEffect, useRef, useState } from 'react'
import {
  ArrowUpFromLine,
  BookOpen,
  Check,
  ClipboardPaste,
  FileVideo,
  History,
  Link2,
  LoaderCircle,
  Monitor,
  RefreshCcw,
  ShieldCheck,
  Sparkles,
  Square,
} from 'lucide-react'
import {
  languages,
  modes,
  pending,
  styles,
  type Enqueued,
  type Job,
  type Options,
  type Profile,
} from '../../src/ai'
import { date, formats, size, type Clip } from '../../src/model'
import { call, describeError, inspectMany, type Item } from './bridge'
import { Choice } from './aiSettings'
import { Library, Reader } from './library'
import { Empty, IconButton, Row, Sheet, Tick } from './ui'
import { statusLabel } from './tasks'
import { isText } from './studio'
import type { Receipt } from './transfer'

export type Remote = {
  items: Item[]
  inbox: Receipt[]
  version: string
  engine: string
  allowed: boolean
  profiles?: Pick<Profile, 'kind' | 'id' | 'name' | 'model'>[]
  settings?: Options
  jobs?: Job[]
  speech?: 'off' | 'local' | 'api'
  vision?: boolean
}
type Props = {
  remote: Remote
  start?: string
  send: () => void
  refresh: () => Promise<void>
  toast: (s: string) => void
  online: boolean
}
type Kind = 'task' | 'file' | 'link'
const fallback: Options = { profile: '', mode: 'auto', style: 'notes', language: 'zh-Hans', vision: false }

export function RemoteAI(props: Props) {
  if (!props.remote.allowed)
    return (
      <section>
        <div className="section-heading">
          <h1>电脑 AI 总结</h1>
        </div>
        <div className="card studio-card">
          <Empty
            icon={ShieldCheck}
            title="等待电脑授权"
            body="请在电脑影墨「设置 → 手机」中找到这台设备，点击「开启 AI」并确认授权。"
          />
          <p className="hint">开启后可以使用电脑的 AI 连接、阅读和编辑知识库。密钥保留在电脑上。</p>
          <button className="primary" disabled={!props.online} onClick={props.refresh}>
            <RefreshCcw />
            重新检查授权
          </button>
        </div>
      </section>
    )
  return <Workspace {...props} />
}

function Workspace({ remote, start, refresh, send, toast, online }: Props) {
  const { items, inbox, profiles = [], jobs = [] } = remote
  const [kind, source] = useState<Kind>('task')
  const [selected, select] = useState(start || '')
  const [search, query] = useState('')
  const [options, set] = useState<Options>(remote.settings || fallback)
  const [link, paste] = useState('')
  const [clip, preview] = useState<Clip>()
  const [picker, show] = useState(false)
  const [library, open] = useState(false)
  const [reader, read] = useState('')
  const [error, fail] = useState('')
  const [busy, wait] = useState('')
  const [count, more] = useState(10)
  const [existing, found] = useState('')
  const inspect = useRef<{ key: string; stopped: boolean } | null>(null)
  const work = jobs.filter(pending)
  const listing = [...work, ...jobs.filter((j) => !pending(j))]
  const notes = jobs.filter((j) => j.status === 'completed')
  const tasks = items.filter(
    (t) => t.format !== 'cover' && ['completed', 'queued', 'running', 'paused'].includes(t.status),
  )
  const task = kind === 'task' ? tasks.find((t) => t.id === selected) : undefined
  const file = kind === 'file' ? inbox.find((f) => f.id === selected) : undefined
  const text = task?.format === 'srt' || (file && isText(file))
  const model = profiles.find((p) => p.id === options.profile)
  const title = (p: (typeof profiles)[number]) =>
    (p.kind === 'codex' ? 'Codex CLI' : p.kind === 'responses' ? 'Responses' : 'Chat') +
    ' · ' +
    p.name +
    (p.model ? ' · ' + p.model : '')
  const opts: Options = {
    ...options,
    mode: text ? 'subtitle' : options.mode,
    vision: !text && options.mode !== 'visual' && options.vision,
  }
  const audio = opts.mode === 'speech' || (opts.mode === 'auto' && remote.speech !== 'off')
  const images = opts.vision || opts.mode === 'visual'
  const disclosures = [
    ['subtitle', 'auto'].includes(opts.mode) ? '字幕或文本' : '',
    audio
      ? (opts.mode === 'auto' ? '无字幕时的' : '') + (remote.speech === 'local' ? '电脑转写文本' : '音频')
      : '',
    images ? '关键画面' : '',
  ]
    .filter(Boolean)
    .join('、')
  const ready = !!(task || file || clip)
  const disabled = !!busy || !online
  const q = search.trim().toLocaleLowerCase()
  const candidates = (
    kind === 'task'
      ? tasks.map((t) => ({
          id: t.id,
          title: t.title,
          body: [formats[t.format], statusLabel(t), date(t.createdAt)].join(' · '),
        }))
      : inbox.map((f) => ({ id: f.id, title: f.name, body: size(f.size) + ' · ' + date(f.createdAt) }))
  ).filter((t) => t.title.toLocaleLowerCase().includes(q))
  function reset() {
    fail('')
    found('')
  }
  function patch(p: Partial<Options>) {
    reset()
    set((v) => ({ ...v, ...p }))
  }
  function change(k: Kind) {
    source(k)
    select('')
    preview(undefined)
    reset()
  }
  function pick(showing: boolean) {
    show(showing)
    query('')
  }
  function stop() {
    const job = inspect.current
    if (job) {
      job.stopped = true
      inspect.current = null
      void call('pc.stop', { key: job.key }).catch(() => {})
    }
  }
  useEffect(() => () => stop(), [])
  async function lookup() {
    if (!link.trim()) {
      fail('请先粘贴链接、分享文案或 BV 号。')
      return
    }
    const job = { key: 'pcai' + Date.now(), stopped: false }
    inspect.current = job
    wait('正在识别')
    reset()
    try {
      const links = await call<string[]>('pc.links', { text: link, key: job.key })
      if (job.stopped) return
      if (links.length !== 1) throw new Error('请一次粘贴一个视频链接。')
      const result = await inspectMany(link, false, job, wait, 'pc.')
      if (job.stopped) return
      if (result.clips.length !== 1 || result.warnings.length)
        throw new Error('该链接包含多个视频，请先在「下载」选择任务，再进行总结。')
      preview(result.clips[0])
    } catch (e) {
      if (!job.stopped) fail(describeError(e))
    } finally {
      if (inspect.current === job) {
        inspect.current = null
        wait('')
      }
    }
  }
  async function run(force = false) {
    if (disabled) return
    if (!ready) {
      if (kind === 'link') await lookup()
      else pick(true)
      return
    }
    if (!model) {
      fail('请先在电脑「AI 设置」中配置文字模型，并在此选择连接。')
      return
    }
    if (images && !remote.vision) {
      fail('请先在电脑的「模型分配」中选择画面服务。')
      return
    }
    if (opts.mode === 'speech' && remote.speech === 'off') {
      fail('请先在电脑设置中选择本机转写或语音服务。')
      return
    }
    reset()
    wait('正在提交')
    try {
      if (clip) {
        const r = await call<{ added: string[]; duplicates: number; analysisError?: string }>('pc.add', {
          items: [
            { ...clip, format: 'mp4', quality: 'best', subtitles: ['auto', 'subtitle'].includes(opts.mode) },
          ],
          summary: opts,
        })
        if (r.analysisError) throw new Error(r.analysisError)
        toast(r.added.length ? '电脑已排队下载并总结' : '已有相同下载，请在总结任务中查看')
        paste('')
        preview(undefined)
      } else {
        const r = await call<Enqueued>('pc.ai.start', {
          ...(file ? { receipt: file.id } : { taskId: task?.id }),
          options: opts,
          force,
        })
        if (r.duplicates.length) {
          found(r.duplicates[0])
          toast('已找到相同的总结任务')
        } else {
          toast('已交给电脑总结')
          select('')
        }
      }
    } catch (e) {
      fail(describeError(e))
    } finally {
      wait('')
      void refresh()
    }
  }
  async function action(j: Job) {
    if (disabled) return
    wait('正在更新')
    try {
      await call('pc.ai.action', { id: j.id, op: pending(j) ? 'cancel' : 'retry' })
      await refresh()
    } catch (e) {
      toast(describeError(e))
    } finally {
      wait('')
    }
  }
  const prior = jobs.find((j) => j.id === existing)
  const showLibrary = (v: boolean) => {
    open(v)
    document.querySelector('main')?.scrollTo(0, 0)
  }
  const label = model ? title(model) : ''
  return (
    <>
      {library ? (
        <section>
          <button className="link" onClick={() => showLibrary(false)}>
            <Sparkles />
            返回电脑总结
          </button>
          <Library
            computer={notes}
            version={notes.map((t) => t.id + '-' + t.updatedAt).join('/')}
            toast={toast}
            read={read}
          />
        </section>
      ) : (
        <section>
          <div className="section-heading">
            <h1>电脑 AI 总结</h1>
            <button className="link" onClick={() => showLibrary(true)}>
              <BookOpen />
              知识库
            </button>
          </div>
          <div className="card studio-card">
            <div className="segmented">
              {(
                [
                  ['task', '电脑任务'],
                  ['file', '已发送'],
                  ['link', '视频链接'],
                ] as const
              ).map(([id, name]) => (
                <button key={id} disabled={disabled} aria-pressed={kind === id} onClick={() => change(id)}>
                  {name}
                </button>
              ))}
            </div>
            {kind === 'link' ? (
              <>
                <div className="paste">
                  <div className="textbox">
                    <Link2 />
                    <textarea
                      rows={3}
                      value={link}
                      disabled={disabled}
                      placeholder="粘贴单个视频链接或分享文案"
                      maxLength={12000}
                      onChange={(e) => {
                        paste(e.target.value)
                        preview(undefined)
                        reset()
                      }}
                    />
                  </div>
                  <div className="paste-foot">
                    <button
                      className="link"
                      disabled={disabled}
                      onClick={async () => {
                        try {
                          paste(((await call<string>('paste')) || '').slice(0, 12000))
                          preview(undefined)
                          reset()
                        } catch (e) {
                          fail(describeError(e))
                        }
                      }}
                    >
                      <ClipboardPaste />
                      粘贴
                    </button>
                    <button
                      className="subtle"
                      disabled={disabled}
                      onClick={() => {
                        paste('')
                        preview(undefined)
                        reset()
                      }}
                    >
                      清空
                    </button>
                  </div>
                </div>
                {clip && <b className="remote-title">{clip.title}</b>}
                <p className="hint">
                  解析确认后，将在电脑下载最高画质 MP4 并生成笔记。原视频会保留在电脑下载目录。
                </p>
              </>
            ) : (
              <>
                <Row
                  title={task?.title || file?.name || (kind === 'task' ? '选择电脑任务' : '选择已发送的文件')}
                  icon={kind === 'task' ? Monitor : FileVideo}
                  disabled={disabled}
                  onClick={() => pick(true)}
                  body={
                    task
                      ? statusLabel(task)
                      : file
                        ? size(file.size)
                        : kind === 'task'
                          ? '支持视频、音频和字幕，可在下载完成后自动总结'
                          : '仅显示这台手机发送的文件'
                  }
                />
                {kind === 'file' && (
                  <button className="link" disabled={disabled} onClick={send}>
                    <ArrowUpFromLine />
                    去发送手机文件
                  </button>
                )}
              </>
            )}
            <div className="duo">
              <Choice
                label="笔记类型"
                value={opts.style}
                labels={styles}
                disabled={disabled}
                change={(v) => patch({ style: v as Options['style'] })}
              />
              <Choice
                label="输出语言"
                value={opts.language}
                labels={languages}
                disabled={disabled}
                change={(v) => patch({ language: v as Options['language'] })}
              />
            </div>
            {!text && (
              <div className="duo">
                <Choice
                  label="分析方式"
                  value={opts.mode}
                  labels={modes}
                  disabled={disabled}
                  change={(v) => patch({ mode: v as Options['mode'] })}
                />
                {opts.mode !== 'visual' && (
                  <button
                    className="check-option"
                    role="checkbox"
                    aria-checked={opts.vision}
                    disabled={disabled}
                    onClick={() => patch({ vision: !opts.vision })}
                  >
                    <Tick on={opts.vision} />
                    分析画面
                  </button>
                )}
              </div>
            )}
            <div className="remote-service">
              <Choice
                label="电脑总结服务"
                disabled={!profiles.length || disabled}
                value={model ? opts.profile : ''}
                labels={{
                  ...(!model ? { '': profiles.length ? '请选择连接' : '暂无连接' } : {}),
                  ...Object.fromEntries(profiles.map((p) => [p.id, title(p)])),
                }}
                change={(v) => patch({ profile: v })}
              />
            </div>
            <p className="hint">
              {model
                ? '电脑将向已选服务发送' + disclosures + '，可能计费。'
                : '请在电脑上配置文字模型，可使用 API 中转或 Codex CLI。'}
            </p>
            {opts.mode === 'auto' && remote.speech === 'off' && (
              <p className="hint">电脑未配置转写，无字幕时可切换为仅分析画面。</p>
            )}
            {error && (
              <p className="err" role="alert">
                {error}
              </p>
            )}
            {prior?.status === 'completed' ? (
              <div className="buttons">
                <button className="secondary" disabled={disabled} onClick={() => run(true)}>
                  重新总结
                </button>
                <button className="primary" onClick={() => read(prior.id)}>
                  <BookOpen />
                  查看已有笔记
                </button>
              </div>
            ) : (
              <button
                className="primary"
                disabled={disabled && !inspect.current}
                onClick={() => {
                  if (inspect.current) {
                    stop()
                    wait('')
                  } else void run()
                }}
              >
                {busy ? <LoaderCircle className="spin" /> : <Sparkles />}
                {busy
                  ? busy + (inspect.current ? ' · 取消' : '')
                  : !ready
                    ? kind === 'link'
                      ? '在电脑上解析'
                      : '选择素材'
                    : clip
                      ? '下载并总结'
                      : '在电脑上总结'}
              </button>
            )}
          </div>
          <div className="section-heading">
            <h2>总结任务{listing.length > 0 && <em>{listing.length}</em>}</h2>
            <button className="subtle" onClick={refresh} disabled={!online}>
              <RefreshCcw />
              刷新
            </button>
          </div>
          {listing.length ? (
            <div className="card remote-jobs">
              {listing.slice(0, count).map((j) => {
                const done = j.status === 'completed'
                return (
                  <div key={j.id} className="remote-job">
                    <button className="grow" disabled={!done} onClick={() => read(j.id)}>
                      <b className="truncate">{j.title}</b>
                      <small>
                        {styles[j.style] || '笔记'} ·{' '}
                        {done
                          ? j.model || '已完成'
                          : pending(j)
                            ? (j.stage || '等待处理') + ' · ' + Math.round(j.progress || 0) + '%'
                            : j.error || j.stage || '未完成'}
                      </small>
                      {pending(j) && <progress value={j.progress || 0} max={100} />}
                    </button>
                    {done ? (
                      <IconButton label="阅读电脑笔记" icon={BookOpen} onClick={() => read(j.id)} />
                    ) : (
                      <IconButton
                        label={pending(j) ? '取消总结' : '重试总结'}
                        icon={pending(j) ? Square : RefreshCcw}
                        disabled={disabled}
                        onClick={() => action(j)}
                      />
                    )}
                  </div>
                )
              })}
            </div>
          ) : (
            <Empty icon={Sparkles} title="暂无电脑总结" body="提交后可以在这里查看进度与笔记" />
          )}
          {listing.length > count && (
            <button className="more" onClick={() => more(count + 20)}>
              查看更多
            </button>
          )}
        </section>
      )}
      {picker && (
        <Sheet title={kind === 'task' ? '选择电脑任务' : '已发送的文件'} close={() => pick(false)}>
          <label className="search">
            <History />
            <input
              type="search"
              placeholder="搜索可用素材"
              value={search}
              onChange={(e) => query(e.target.value)}
            />
          </label>
          {candidates.length ? (
            candidates.map((t) => (
              <Row
                key={t.id}
                title={t.title}
                body={t.body}
                icon={FileVideo}
                extra={t.id === selected ? <Check /> : undefined}
                onClick={() => {
                  select(t.id)
                  reset()
                  pick(false)
                }}
              />
            ))
          ) : (
            <>
              <Empty
                icon={FileVideo}
                title="没有找到可用素材"
                body={q ? '试试其他关键词' : '可以先把手机素材发送到电脑'}
              />
              {!q && (
                <button className="primary" onClick={send}>
                  去发送文件
                </button>
              )}
            </>
          )}
        </Sheet>
      )}
      {reader && (
        <Reader
          id={reader}
          key={reader}
          profile={{ model: label }}
          desktop={{ profile: model?.id || '' }}
          close={() => read('')}
          toast={toast}
          changed={() => void refresh()}
        />
      )}
    </>
  )
}
