import { useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowRightLeft, BookOpen, Download, Sparkles, UserRound } from 'lucide-react'
import { formats, qualityLabels, qualities, type Clip, type Format, type Operation } from '../../src/model'
import {
  active,
  call,
  defaults,
  describeError,
  empty,
  inspectMany,
  type Choices,
  type Snapshot,
  type Item,
} from './bridge'
import { Brand, Options } from './ui'
import { Composer, Extras, Results, type Preview, type DownloadSheet } from './download'
import { HistoryView, Queue, RemoveSheet, TaskDetails } from './tasks'
import { Preferences, PreferenceDialog, type PreferenceSheet } from './preferences'
import { AISettings, initialProfile, type Profile } from './aiSettings'
import { Studio, AnalysisQueue, initialJob, taskDoc } from './studio'
import { Library, Reader } from './library'
import { DeviceButton, Devices, type Device } from './devices'
import { Desktop } from './desktop'
import './style.css'
import './studio.css'
import './devices.css'

type Page = 'download' | 'convert' | 'ai' | 'library' | 'history' | 'me'
type Dialog =
  DownloadSheet | PreferenceSheet | 'preview' | 'task' | 'delete' | 'ai-settings' | 'reader' | 'devices'
const nav = [
  ['download', '下载', Download],
  ['convert', '转换', ArrowRightLeft],
  ['ai', 'AI 总结', Sparkles],
  ['library', '知识库', BookOpen],
  ['me', '我的', UserRound],
] as const

function App() {
  const [page, setPage] = useState<Page>('download')
  const [dialog, sheet] = useState<Dialog | null>(null)
  const close = () => sheet(null)
  const [remote, desk] = useState(false)
  const [device, setDevice] = useState<Device>({ paired: false })
  const switcher = () => sheet('devices')
  const [state, setState] = useState<Snapshot>(empty)
  const [options, choose] = useState<Choices>(defaults)
  const [text, setText] = useState('')
  const [busy, loading] = useState('')
  const [issue, problem] = useState('')
  const [result, preview] = useState<Preview>({ clips: [], warnings: [] })
  const [profile, setProfile] = useState<Profile>(initialProfile)
  const [summarize, aiDraft] = useState(initialJob)
  const [convert, convertDraft] = useState(initialJob)
  const [note, book] = useState('')
  const [edition, changeVersion] = useState(0)
  const [focus, detail] = useState('')
  const [selection, select] = useState<string[] | null>(null)
  const [targets, remove] = useState<string[]>([])
  const [message, show] = useState('')
  const timer = useRef<number>(0)
  const job = useRef<{ key: string; stopped: boolean } | null>(null)
  const main = useRef<HTMLDivElement>(null)
  const ready = useRef(false)
  const seq = useRef(0)
  const focused = state.items.find((t) => t.id === focus)
  const toast = useCallback((s: string) => {
    show(s)
    clearTimeout(timer.current)
    timer.current = window.setTimeout(() => show(''), 3100)
  }, [])
  const refresh = useCallback(async () => {
    const ticket = ++seq.current
    const data = await call<Snapshot>('state')
    if (ticket !== seq.current) return
    if (!ready.current) {
      choose({ ...defaults, ...data.settings })
      ready.current = true
    }
    setState(data)
  }, [])
  function change(s: string) {
    setText(s)
    problem('')
  }
  function go(to: Page) {
    select(null)
    close()
    show('')
    setPage(to)
    main.current?.scrollTo(0, 0)
  }
  function stop() {
    const current = job.current
    if (current) {
      current.stopped = true
      job.current = null
      void call('stop', { key: current.key }).catch(() => {})
    }
    loading('')
  }
  useEffect(() => {
    const shared = (e: Event) => {
      const value = String((e as CustomEvent).detail || '')
      if (!window.inkDismiss) {
        stop()
        go('download')
      }
      setText((prev) => (prev.trim() ? prev.trim() + '\n' : '') + value)
      problem('')
      toast('已接收分享，请确认后解析')
    }
    const clear = () => show('')
    window.addEventListener('ink.sheet', clear)
    const wake = () => void refresh().catch((e) => toast(describeError(e)))
    window.addEventListener('ink.share', shared)
    window.addEventListener('ink.resume', wake)
    void call<Device>('pc.view')
      .then(setDevice)
      .catch((e) => toast(describeError(e)))
    void call<Profile>('ai.view')
      .then(setProfile)
      .catch((e) => toast(describeError(e)))
    void call('ready')
      .then(wake)
      .catch((e) => toast(describeError(e)))
    return () => {
      window.removeEventListener('ink.sheet', clear)
      window.removeEventListener('ink.share', shared)
      window.removeEventListener('ink.resume', wake)
    }
  }, [refresh, toast])
  useEffect(() => {
    if (dialog) show('')
  }, [dialog])
  const running = state.items.some(active)
  useEffect(() => {
    if (!running) return
    let ended = false
    let id: number
    const poll = async () => {
      try {
        if (!document.hidden) await refresh()
      } catch (e) {
        toast(describeError(e))
      }
      if (!ended) id = window.setTimeout(poll, 1000)
    }
    id = window.setTimeout(poll, 600)
    return () => {
      ended = true
      clearTimeout(id)
    }
  }, [running, refresh, toast])
  useEffect(() => {
    window.inkBack = () => {
      if (window.inkDismiss) {
        window.inkDismiss()
        return true
      }
      if (dialog) {
        close()
        return true
      }
      if (remote) return window.pcBack?.() || false
      if (selection) {
        select(null)
        return true
      }
      if (page !== 'download') {
        go('download')
        return true
      }
      if (busy) {
        stop()
        return true
      }
      return false
    }
    return () => {
      delete window.inkBack
    }
  })
  async function run(name: string, data: object = {}) {
    try {
      const response = await call(name, data)
      await refresh()
      return response
    } catch (e) {
      toast(describeError(e))
      return null
    }
  }
  function save(partial: Partial<Choices>) {
    choose((prev) => ({ ...prev, ...partial }))
    void call('configure', partial).catch((e) => toast(describeError(e)))
  }
  async function inspect() {
    if (job.current) {
      stop()
      return
    }
    if (!text.trim()) {
      problem('请先粘贴链接、分享文案或 BV 号。')
      return
    }
    const current = { key: 'inspect' + Date.now(), stopped: false }
    job.current = current
    loading('识别链接中')
    problem('')
    try {
      const parsed = await inspectMany(text, options.playlist, current, loading)
      if (!current.stopped) {
        preview(parsed)
        sheet('preview')
      }
    } catch (e) {
      if (!current.stopped) problem(describeError(e))
    } finally {
      if (job.current === current) {
        job.current = null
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
    const r = await call<{ added: string[]; duplicates: number }>('add', { items })
    if (r.added.length) change('')
    close()
    toast(
      (r.added.length ? '已添加 ' + r.added.length + ' 项' : '') +
        (r.duplicates ? ' 已跳过 ' + r.duplicates + ' 项重复任务' : ''),
    )
    await refresh()
  }
  const open = (item: Item) => {
    detail(item.id)
    sheet('task')
  }
  const act = (item: Item, op: Operation) => {
    void run('action', { id: item.id, op })
  }
  const ask = (ids: string[]) => {
    remove(ids)
    sheet('delete')
  }
  const read = (id: string) => {
    book(id)
    sheet('reader')
  }
  const settings = () => sheet('ai-settings')
  const history = () => go('history')
  const hooks = {
    items: state.items.filter((t) => ['download', 'convert', 'pull', 'push'].includes(t.kind)),
    act,
    open,
    play: (item: Item) => void run('view', { id: item.id, index: 0 }),
  }
  const studio = { profile, ready: !!state.localReady, items: hooks.items, toast, refresh, settings }
  const queue = (kind: 'download' | 'convert') => (
    <Queue
      {...hooks}
      items={hooks.items.filter((t) => t.kind === kind)}
      kind={kind}
      pauseAll={() => void run('pauseAll', { kind })}
      history={history}
    />
  )
  function fromTask(t: Item, to: 'ai' | 'convert') {
    const draft = to === 'ai' ? summarize : convert
    const doc = taskDoc(t)
    const update = to === 'ai' ? aiDraft : convertDraft
    if (draft.docs.length >= 20) {
      toast('已有 20 个待处理素材')
      return
    }
    update({
      ...draft,
      kind: 'file',
      caption: undefined,
      docs: [doc, ...draft.docs.filter((d) => d.taskId !== doc.taskId)],
    })
    go(to)
  }
  return (
    <div className={'app ' + options.theme} style={{ fontSize: options.font + '%' }}>
      <header className="top" aria-hidden={!!dialog}>
        <Brand dark={options.theme === 'graphite'} />
        <DeviceButton remote={remote} open={switcher} />
      </header>
      {remote ? (
        <Desktop
          key={device.host + '-' + device.port}
          host={device.host || ''}
          local={state}
          hooks={hooks}
          refresh={refresh}
          switcher={switcher}
          toast={toast}
          options={options}
          save={save}
          text={text}
          change={change}
        />
      ) : (
        <>
          <main ref={main} aria-hidden={!!dialog} className={dialog ? 'locked' : ''}>
            <div className="page" key={page}>
              {page === 'download' && (
                <>
                  <Composer
                    text={text}
                    change={change}
                    options={options}
                    busy={busy}
                    go={inspect}
                    issue={issue}
                    toast={toast}
                    sheet={sheet}
                  />
                  {queue('download')}
                </>
              )}
              {page === 'convert' && (
                <>
                  <Studio {...studio} draft={convert} update={convertDraft} />
                  {queue('convert')}
                </>
              )}
              {page === 'ai' && (
                <>
                  <Studio {...studio} ai draft={summarize} update={aiDraft} />
                  <AnalysisQueue {...hooks} items={state.items} read={read} library={() => go('library')} />
                </>
              )}
              {page === 'library' && (
                <Library
                  toast={toast}
                  read={read}
                  version={edition + '-' + state.items.filter((t) => t.noteId).length}
                />
              )}
              {page === 'history' && (
                <HistoryView {...hooks} select={selection} setSelect={select} remove={ask} />
              )}
              {page === 'me' && (
                <Preferences
                  devices={switcher}
                  settings={settings}
                  history={history}
                  data={state}
                  options={options}
                  save={save}
                  open={sheet}
                />
              )}
            </div>
          </main>
          <nav aria-label="主导航" aria-hidden={!!dialog}>
            {nav.map(([id, label, Icon]) => (
              <button key={id} aria-current={page === id ? 'page' : undefined} onClick={() => go(id)}>
                <span>
                  <Icon />
                </span>
                {label}
              </button>
            ))}
          </nav>
        </>
      )}
      {dialog === 'devices' ? (
        <Devices
          device={device}
          remote={remote}
          setDevice={setDevice}
          close={close}
          toast={toast}
          choose={(pc) => {
            stop()
            go('download')
            desk(pc)
          }}
        />
      ) : dialog === 'format' ? (
        <Options
          title="保存格式"
          labels={formats}
          value={options.format}
          onChange={(s) => save({ format: s as Format })}
          close={close}
        />
      ) : dialog === 'quality' ? (
        <Options
          title="视频画质"
          labels={Object.fromEntries(qualities.map((k) => [k, qualityLabels[k]]))}
          value={options.quality}
          onChange={(quality) => save({ quality })}
          close={close}
        />
      ) : dialog === 'extras' ? (
        <Extras value={options} save={save} close={close} />
      ) : dialog === 'preview' ? (
        <Results result={result} options={options} close={close} submit={submit} />
      ) : dialog === 'reader' ? (
        <Reader
          peer={device.paired ? device.id : undefined}
          key={note}
          id={note}
          profile={profile}
          close={close}
          toast={toast}
          changed={() => {
            changeVersion((v) => v + 1)
            void refresh().catch((e) => toast(describeError(e)))
          }}
        />
      ) : dialog === 'ai-settings' ? (
        <AISettings
          close={close}
          profile={profile}
          state={state}
          toast={toast}
          update={setProfile}
          refresh={refresh}
        />
      ) : dialog === 'task' ? (
        focused && (
          <TaskDetails
            read={read}
            fromTask={fromTask}
            item={focused}
            act={act}
            close={close}
            remove={ask}
            run={run}
          />
        )
      ) : dialog === 'delete' ? (
        <RemoveSheet
          ids={targets}
          items={state.items}
          close={close}
          toast={toast}
          submit={async (files) => {
            const count = await call<number>('remove', { ids: targets, deleteFiles: files })
            select(null)
            close()
            toast('已删除 ' + count + ' 条记录')
            await refresh()
          }}
        />
      ) : dialog ? (
        <PreferenceDialog
          name={dialog}
          data={state}
          save={save}
          options={options}
          close={close}
          run={run}
          toast={toast}
        />
      ) : null}
      {message && (
        <div role="status" className="toast">
          {message}
        </div>
      )}
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
