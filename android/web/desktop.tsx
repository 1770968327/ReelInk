import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowRightLeft,
  ArrowUpDown,
  Download,
  DownloadCloud,
  History,
  Pause,
  Play,
  RefreshCcw,
  Sparkles,
  Square,
  WifiOff,
} from 'lucide-react'
import {
  formats,
  qualityLabels,
  qualities,
  size,
  type Clip,
  type Format,
  type Operation,
} from '../../src/model'
import {
  active,
  call,
  complete,
  describeError,
  inspectMany,
  type Choices,
  type Snapshot,
  type Item,
} from './bridge'
import { Options, Platform, Row, Sheet } from './ui'
import { Composer, Extras, Results, type Preview, type DownloadSheet } from './download'
import { HistoryView, Queue, statusLabel, type TaskHooks } from './tasks'
import { ConvertOnPC, Transfers } from './transfer'

import { RemoteAI, type Remote } from './remoteAI'
import { pending as summarizing } from '../../src/ai'

type Screen = 'download' | 'convert' | 'transfer' | 'ai' | 'history'
const nav = [
  ['download', '下载', Download],
  ['convert', '转换', ArrowRightLeft],
  ['ai', 'AI 总结', Sparkles],
  ['transfer', '互传', ArrowUpDown],
  ['history', '电脑历史', History],
] as const
type Props = {
  host: string
  local: Snapshot
  hooks: TaskHooks
  refresh: () => Promise<void>
  switcher: () => void
  toast: (s: string) => void
  options: Choices
  save: (value: Partial<Choices>) => void
  text: string
  change: (value: string) => void
}
type Panel = DownloadSheet | 'preview' | 'task' | null

export function Desktop({
  host,
  local,
  hooks,
  refresh,
  switcher,
  toast,
  options,
  save,
  text,
  change,
}: Props) {
  const [page, setPage] = useState<Screen>('download')
  const [start, useTask] = useState('')
  const [panel, setPanel] = useState<Panel>(null)
  const [focus, detail] = useState('')
  const [remote, update] = useState<Remote>()
  const [busy, loading] = useState('')
  const [problem, issue] = useState('')
  const [offline, fail] = useState('')
  const [result, preview] = useState<Preview>({ clips: [], warnings: [] })
  const [command, wait] = useState('')
  const main = useRef<HTMLDivElement>(null)
  const generation = useRef(0)
  const inspecting = useRef<{ key: string; stopped: boolean } | null>(null)
  const close = () => setPanel(null)
  const rows = remote?.items || []
  const inbox = remote?.inbox || []
  const online = !!remote && !offline
  const current = rows.find((t) => t.id === focus)
  const pending =
    remote?.jobs?.some(summarizing) ||
    rows.some(active) ||
    local.items.some((t) => active(t) && ['push', 'pull'].includes(t.kind))
  const sync = useCallback(async () => {
    const ticket = ++generation.current
    try {
      const value = await call<Remote>('pc.state', { ai: true })
      if (ticket !== generation.current) return
      if (!Array.isArray(value?.items) || !Array.isArray(value?.inbox))
        throw new Error('请升级对应版本的桌面端。')
      update({
        ...value,
        items: value.items.map((t) => ({
          ...t,
          kind: t.platform === 'local' ? 'convert' : 'download',
          remote: true,
        })),
      })
      fail('')
    } catch (e) {
      if (ticket !== generation.current) return
      fail(describeError(e))
    }
  }, [])
  function stop() {
    if (inspecting.current) {
      const job = inspecting.current
      job.stopped = true
      inspecting.current = null
      void call('pc.stop', { key: job.key }).catch(() => {})
    }
    loading('')
  }
  function go(next: Screen, id = '') {
    useTask(id)
    stop()
    close()
    setPage(next)
    issue('')
    main.current?.scrollTo(0, 0)
  }
  useEffect(() => {
    const share = () => {
      if (!window.inkDismiss) go('download')
    }
    const wake = () => void sync()
    window.addEventListener('ink.share', share)
    window.addEventListener('ink.resume', wake)
    void sync()
    return () => {
      window.removeEventListener('ink.share', share)
      window.removeEventListener('ink.resume', wake)
      stop()
      generation.current++
    }
  }, [sync])
  useEffect(() => {
    let done = false
    let timer: number
    const poll = async () => {
      if (!document.hidden) await sync()
      if (!done) timer = window.setTimeout(poll, interval)
    }
    const interval = offline ? 15000 : pending ? 1900 : 5300
    timer = window.setTimeout(poll, interval)
    return () => {
      done = true
      clearTimeout(timer)
    }
  }, [pending, sync, offline])
  useEffect(() => {
    window.pcBack = () => {
      if (panel) {
        close()
        return true
      }
      if (busy) {
        stop()
        return true
      }
      if (page !== 'download') {
        go('download')
        return true
      }
      return false
    }
    return () => {
      delete window.pcBack
    }
  })
  async function inspect() {
    if (inspecting.current) {
      stop()
      return
    }
    if (!online) {
      issue('请先连接电脑。')
      void sync()
      return
    }
    if (!text.trim()) {
      issue('请先粘贴链接、分享文案或 BV 号。')
      return
    }
    const job = { key: 'remote' + Date.now(), stopped: false }
    inspecting.current = job
    loading('电脑正在识别')
    issue('')
    try {
      const data = await inspectMany(text, options.playlist, job, loading, 'pc.')
      if (!job.stopped) {
        preview(data)
        setPanel('preview')
      }
    } catch (e) {
      if (!job.stopped) issue(describeError(e))
    } finally {
      if (inspecting.current === job) {
        inspecting.current = null
        loading('')
      }
    }
  }
  async function submit(clips: Clip[], quality: string) {
    const { format, subtitles, cover } = options
    const media = format === 'mp4' || format === 'mp3'
    const items = clips.map((c) => ({
      ...c,
      format,
      quality: format === 'mp4' ? quality : 'best',
      subtitles: media && subtitles,
      cover: media && cover,
    }))
    const r = await call<{ added: string[]; duplicates: number }>('pc.add', { items, summary: false })
    if (r.added.length) change('')
    close()
    toast('电脑已添加 ' + r.added.length + ' 项' + (r.duplicates ? '，跳过重复 ' + r.duplicates + ' 项' : ''))
    await sync()
  }
  const act = async (t: Item, op: Operation) => {
    if (command) return
    wait(op)
    try {
      await call('pc.action', { id: t.id, op })
      await sync()
    } catch (e) {
      toast(describeError(e))
    } finally {
      wait('')
    }
  }
  const open = (t: Item) => {
    detail(t.id)
    setPanel('task')
  }
  const pause = async (items: Item[]) => {
    if (command) return
    wait('pause')
    let count = 0
    try {
      for (const t of items.filter(active)) {
        await call('pc.action', { id: t.id, op: 'pause' })
        count++
      }
      toast('已暂停 ' + count + ' 项')
    } catch (e) {
      toast(describeError(e))
    } finally {
      wait('')
      void sync()
    }
  }
  function queue(kind: Item['kind']) {
    const items = rows.filter((t) => t.kind === kind)
    return (
      <Queue
        kind={kind === 'convert' ? 'convert' : 'download'}
        items={items}
        open={open}
        act={act}
        play={open}
        history={() => go('history')}
        pauseAll={() => pause(items)}
      />
    )
  }
  async function pull(t: Item, index = 0, format = t.format) {
    if (command) return
    if (
      local.items.some(
        (i) => i.target === t.id && (i.attachment || 0) === index && (active(i) || i.status === 'paused'),
      )
    ) {
      go('transfer')
      toast('已有相同任务，请查看传输记录')
      return
    }
    wait('pull')
    try {
      await call('create', {
        kind: 'pull',
        sources: [{ id: t.id, title: t.title, attachment: index, format }],
      })
      await refresh()
      go('transfer')
      toast('已加入传输队列')
    } catch (e) {
      toast(describeError(e))
    } finally {
      wait('')
    }
  }
  return (
    <>
      <main ref={main} className={panel ? 'locked' : ''} aria-hidden={!!panel}>
        <div className="page" key={page}>
          <button
            className={'pc-info' + (offline ? ' pc-lost' : '')}
            onClick={() => (offline ? sync() : switcher())}
          >
            <span className="grow truncate">
              <i />
              {offline ? '电脑离线' : online ? '已连接 · ' + host : '正在连接电脑…'}
            </span>
            {offline ? (
              <>
                <RefreshCcw />
                重连
              </>
            ) : (
              <small>{remote?.version ? '轻存 ' + remote.version : ''}</small>
            )}
          </button>
          {offline && (
            <p className="err" role="alert">
              {offline}
            </p>
          )}
          {page === 'download' && (
            <>
              <Composer
                remote
                text={text}
                change={(v) => {
                  change(v)
                  issue('')
                }}
                options={options}
                busy={busy}
                go={inspect}
                issue={problem}
                toast={toast}
                sheet={setPanel}
              />
              {online && queue('download')}
            </>
          )}
          {page === 'convert' && (
            <>
              <ConvertOnPC
                online={online}
                inbox={inbox}
                refresh={sync}
                send={() => go('transfer')}
                toast={toast}
              />
              {online && queue('convert')}
            </>
          )}
          {page === 'ai' && remote && (
            <RemoteAI
              remote={remote}
              start={start}
              send={() => go('transfer')}
              toast={toast}
              refresh={sync}
              online={online}
            />
          )}
          {page === 'transfer' && (
            <Transfers
              {...hooks}
              items={local.items}
              online={online}
              inbox={inbox}
              refresh={refresh}
              toast={toast}
              convert={() => go('convert')}
            />
          )}
          {page === 'history' && online && (
            <HistoryView
              pc
              items={rows}
              act={act}
              open={open}
              play={open}
              select={null}
              setSelect={() => {}}
              remove={() => {}}
            />
          )}
          {offline && (
            <button className="link retry-link" onClick={switcher}>
              <WifiOff />
              管理连接或切回本机
            </button>
          )}
        </div>
      </main>
      <nav aria-label="电脑导航" aria-hidden={!!panel}>
        {nav.map(([id, label, Icon]) => (
          <button key={id} aria-current={page === id ? 'page' : undefined} onClick={() => go(id)}>
            <span>
              <Icon />
            </span>
            {label}
          </button>
        ))}
      </nav>
      {panel === 'format' ? (
        <Options
          title="保存格式"
          labels={formats}
          value={options.format}
          onChange={(s) => save({ format: s as Format })}
          close={close}
        />
      ) : panel === 'quality' ? (
        <Options
          title="视频画质"
          labels={Object.fromEntries(qualities.map((k) => [k, qualityLabels[k]]))}
          value={options.quality}
          onChange={(quality) => save({ quality })}
          close={close}
        />
      ) : panel === 'extras' ? (
        <Extras remote value={options} save={save} close={close} />
      ) : panel === 'preview' ? (
        <Results remote result={result} options={options} close={close} submit={submit} />
      ) : panel === 'task' ? (
        <Sheet title="电脑任务" close={close}>
          {!current ? (
            <p className="hint">{offline || '电脑任务已移除。'}</p>
          ) : (
            <>
              <div className="details">
                <h3>{current.title}</h3>
                <p>
                  <Platform site={current.platform} label /> · {formats[current.format]} ·{' '}
                  {statusLabel(current)}
                  {current.total ? ' · ' + size(current.total) : ''}
                </p>
                {current.warning && <p>{current.warning}</p>}
                {current.error && <p className="err">{current.error}</p>}
              </div>
              {complete(current) && (
                <>
                  <p className="hint">保存一份副本到手机的 LiteSave 媒体目录，电脑上的原文件会保留。</p>
                  <button className="primary" disabled={!!command} onClick={() => pull(current)}>
                    <DownloadCloud />
                    保存到手机
                  </button>
                  {current.attachments?.map((file, i) => (
                    <Row
                      key={file.index}
                      title={
                        '接收' +
                        (file.format === 'srt' ? '字幕' : '封面') +
                        (current.attachments!.length > 1 ? ' · ' + (i + 1) : '')
                      }
                      icon={Download}
                      disabled={!!command}
                      onClick={() => pull(current, file.index, file.format)}
                    />
                  ))}
                </>
              )}
              {current.format !== 'cover' &&
                (complete(current) || active(current) || current.status === 'paused') && (
                  <Row
                    icon={Sparkles}
                    title="电脑 AI 总结"
                    onClick={() => go('ai', current.id)}
                    disabled={!!command || !online}
                  />
                )}
              {active(current) && (
                <Row
                  icon={Pause}
                  title="暂停电脑任务"
                  onClick={() => act(current, 'pause')}
                  disabled={!!command}
                />
              )}
              {current.status === 'paused' && (
                <Row
                  icon={Play}
                  title="继续电脑任务"
                  onClick={() => act(current, 'resume')}
                  disabled={!!command}
                />
              )}
              {['failed', 'cancelled'].includes(current.status) && (
                <Row
                  icon={RefreshCcw}
                  title="重新尝试"
                  onClick={() => act(current, 'retry')}
                  disabled={!!command}
                />
              )}
              {(active(current) || current.status === 'paused') && (
                <Row
                  icon={Square}
                  danger
                  title="取消电脑任务"
                  onClick={() => act(current, 'cancel')}
                  disabled={!!command}
                />
              )}
            </>
          )}
        </Sheet>
      ) : null}
    </>
  )
}
