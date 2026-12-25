import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { restoreAppearance } from './typography'
import { useReveal } from './transitions'
import { Columns2, Rows2 } from 'lucide-react'
import { Kbd, KbdGroup } from './components/ui/kbd'
import { Sidebar } from './Workspace'
import { WallpaperProvider, WorkspaceMain } from './Wallpapers'
import { WorkspaceSearch } from './WorkspaceResults'
import { WindowBar } from './WindowBar'
import { Button } from './components/ui/button'
import { Textarea } from './components/ui/textarea'
import { createPortal } from 'react-dom'
import { call, chooseFiles, chooseFolder, clipboardText, desktop, fileDrop } from './api'
import {
  active,
  basename,
  choices,
  defaults,
  message,
  sites,
  useFormats,
  type Clip,
  type Page,
  type Settings,
  type Translation,
} from './model'
import { Checkbox, GlyphButton, Icon, MediaFields, SiteMark } from './control'
import { Directory, Preferences, Translate, type PreferenceTab } from './Preferences'
import { Board, History, TaskDetails, type Ops, type QueueFilter } from './Tasks'
import { Preview } from './Preview'
import { useProbe, useQueue } from './hooks'
import { AISettings } from './AISettings'
import { AIWork } from './AIWork'
import { Library } from './Library'
import { ComponentNotice } from './Components'
import { pending as aiPending } from './ai'
import { Reader } from './Reader'
import {
  asFile,
  asTask,
  initialAI,
  mergeSources,
  optionsFor,
  describe,
  type Material,
  type Options,
  type Enqueued,
} from './ai'

export default function App() {
  useLayoutEffect(restoreAppearance, [])
  const { data, error, reload } = useQueue()
  const [folded, fold] = useState(false)
  const [split, setSplit] = useState(() => {
    try {
      return localStorage.getItem('reelink.layout') !== 'rows'
    } catch {
      return true
    }
  })
  function layout(next: boolean) {
    setSplit(next)
    try {
      localStorage.setItem('reelink.layout', next ? 'split' : 'rows')
    } catch {
      /* In-memory preference */
    }
  }
  const [page, navigate] = useState<Page>('download')
  const [queueFilters, setQueueFilters] = useState<{ download: QueueFilter; convert: QueueFilter }>({
    download: 'all',
    convert: 'all',
  })
  const changeQueueFilter = (filter: QueueFilter) => {
    if (page === 'download' || page === 'convert')
      setQueueFilters((current) => ({ ...current, [page]: filter }))
  }
  const sheet = useReveal(page)
  const [phoneOn, indicate] = useState(false)
  const [dialog, show] = useState<'' | 'prefs' | 'ai' | 'search'>('')
  const [preferenceTab, setPreferenceTab] = useState<PreferenceTab>('download')
  function openPreferences(tab: PreferenceTab = 'download') {
    setPreferenceTab(tab)
    show('prefs')
  }
  const ai = data.ai ?? initialAI
  const [reader, read] = useState<{ id: string; time?: number }>()
  const [materials, setMaterials] = useState<Material[]>([])
  const [extras, override] = useState<Partial<Options>>({})
  const [summary, schedule] = useState<Options | boolean>()
  const noteOptions = { ...optionsFor(ai.settings), ...extras }
  if (!ai.profiles.some((p) => p.id === noteOptions.profile)) noteOptions.profile = ai.settings.profile
  const requested = summary ?? ai.settings.auto
  const usePlan = typeof requested === 'object' ? requested : optionsFor(ai.settings)
  const [id, details] = useState('')
  const [cookie, login] = useState('')
  const [text, write] = useState('')
  const [playlist, expand] = useState(false)
  const [files, setFiles] = useState<string[]>([])
  const [tip, say] = useState('')
  const [drag, over] = useState(false)
  const [issue, fail] = useState('')
  const [saving, setSaving] = useState(false)
  const [reading, setReading] = useState(false)
  const [translation, translate] = useState<Translation>()
  const [options, update] = useState<Partial<Settings>>({})
  const [localOptions, convert] = useState<Partial<Settings>>({ format: 'mp4' })
  const input = useRef<HTMLTextAreaElement>(null)
  const timeout = useRef(0)
  const recentCopy = useRef('')
  const webProbe = useProbe()
  const fileProbe = useProbe()
  const local = page === 'convert'
  const probe = local ? fileProbe : webProbe
  const settings: Settings = local ? { ...data.settings, ...localOptions } : { ...data.settings, ...options }
  const available = useFormats(probe.selected, local)
  if (available.length && !available.includes(settings.format)) settings.format = available[0]
  const focused = data.items.find((t) => t.id === id)
  const toast = useCallback((s: string) => {
    window.clearTimeout(timeout.current)
    say(s)
    timeout.current = window.setTimeout(() => say(''), 3700)
  }, [])
  const close = () => {
    show('')
    details('')
  }
  const nav = (p: Page) => {
    fail('')
    read(undefined)
    if (page !== p) fold(false)
    navigate(p)
    window.scrollTo(0, 0)
  }
  const change = (patch: Partial<Settings>) =>
    local ? convert((prev) => ({ ...prev, ...patch })) : update((prev) => ({ ...prev, ...patch }))
  const edit = (v: string) => {
    write(v)
    fail('')
    if (webProbe.batch) webProbe.stop()
  }
  const remember = async (patch: Partial<Settings> & { cookies?: string }) => {
    await call('configure', patch)
    await reload()
  }
  const save = async (next: Settings, path: string) => {
    await remember({ ...next, cookies: path })
    login(path)
    update({})
    if (path !== cookie) webProbe.stop()
    toast('设置已保存')
  }
  const folder = async () => {
    try {
      const directory = await chooseFolder()
      if (directory) await remember({ directory })
    } catch (err) {
      toast(message(err))
    }
  }
  async function paste() {
    try {
      const contents = await clipboardText()
      if (!contents.trim()) {
        toast('剪贴板里没有文字')
        return
      }
      const now = text.trim()
      edit(now && now !== contents.trim() ? now + '\n' + contents.trim() : contents.trim())
      input.current?.focus()
    } catch {
      toast('无法读取剪贴板，请按 Ctrl + V 粘贴')
    }
  }
  useEffect(() => {
    if (!data.settings.clipboard || !desktop || page !== 'download' || dialog || id || text || webProbe.batch)
      return
    let valid = true
    const onFocus = async () => {
      try {
        const contents = await clipboardText()
        if (!valid || !contents || recentCopy.current === contents) return
        const links = await call<string[]>('links', { text: contents, auto: true })
        if (valid && links.length) {
          recentCopy.current = contents
          write(links.join('\n'))
          toast('已填入剪贴板中的链接')
        }
      } catch {
        /* Ignore non-media clipboard data. */
      }
    }
    window.addEventListener('focus', onFocus)
    return () => {
      valid = false
      window.removeEventListener('focus', onFocus)
    }
  }, [data.settings.clipboard, page, dialog, id, text, webProbe.batch, toast])
  function inspectFiles(list: string[]) {
    const unique = [...new Set(list)]
    if (!unique.length) return
    if (unique.length > 200) {
      toast('一次最多添加 200 个文件')
      return
    }
    nav('convert')
    fold(false)
    setFiles(unique)
    fileProbe.begin(unique, true, false, '')
  }
  const dropRef = useRef(inspectFiles)
  dropRef.current = (paths) => {
    if (document.querySelector('dialog[open]')) return
    if (page === 'summary') {
      const next = mergeSources(materials, paths.map(asFile))
      if (next.length > 200) toast('一次最多选择 200 项')
      else setMaterials(next)
    } else inspectFiles(paths)
  }
  useEffect(() => fileDrop((paths) => dropRef.current(paths), over), [])
  async function selectFiles() {
    try {
      inspectFiles(await chooseFiles())
    } catch (err) {
      toast(message(err))
    }
  }
  async function analyze() {
    if (webProbe.busy) {
      webProbe.stop()
      return
    }
    fail('')
    if (!text.trim()) {
      fail('请先粘贴视频链接或分享文案。')
      input.current?.focus()
      return
    }
    setReading(true)
    try {
      const urls = await call<string[]>('links', { text })
      if (!urls.length) {
        fail('请粘贴完整的 http 或 https 视频网址，也可输入 BV、av 号。')
        input.current?.focus()
        return
      }
      webProbe.begin(urls, false, playlist, cookie)
    } catch (err) {
      fail(message(err))
    } finally {
      setReading(false)
    }
  }
  async function start() {
    if (saving || !probe.selected.length || probe.busy) return
    setSaving(true)
    try {
      const items = probe.selected.map((c: Clip) => choices(c, settings, translation))
      const unresolved = probe.batch
        ? Object.keys(probe.batch.failures).map((i) => probe.batch!.urls[Number(i)])
        : []
      const wantsNote = !local && settings.format !== 'cover' && requested
      const result = await call<Enqueued & { analysis?: Enqueued; analysisError?: string }>('add', {
        items,
        ...(data.ai ? { summary: wantsNote } : {}),
      })
      const count = result.added.length,
        skipped = result.duplicates.length
      if (count) changeQueueFilter('all')
      if (result.analysisError) toast('已提交下载，添加总结失败。' + result.analysisError)
      else if (result.analysis?.added.length)
        toast('已添加 ' + result.analysis.added.length + ' 个总结任务，可在 AI 总结页查看')
      else if (result.analysis?.duplicates.length) toast('已有相同的总结任务，可在 AI 总结页查看')
      else if (skipped)
        toast((count ? '已添加 ' + count + ' 项，' : '') + '已跳过 ' + skipped + ' 个重复任务')
      else toast('已添加 ' + count + ' 个' + (local ? '转换' : '下载') + '任务')
      probe.stop()
      if (local) setFiles([])
      else {
        schedule(undefined)
        write(unresolved.join('\n'))
        if (unresolved.length) fail('已保留 ' + unresolved.length + ' 条解析失败的链接，可修改后重试。')
      }
      await reload()
    } catch (err) {
      toast(message(err))
    } finally {
      setSaving(false)
    }
  }
  const ops: Ops = {
    refresh: reload,
    toast,
    hasNote: (taskId) => ai.jobs.some((j) => j.taskId === taskId && j.status === 'completed'),
    summarize: (t) => {
      close()
      const job = ai.jobs.find((j) => j.taskId === t.id && j.status === 'completed')
      if (job) {
        nav('library')
        read({ id: job.id })
      } else {
        setMaterials((prev) => mergeSources(prev, [asTask(t)]))
        nav('summary')
      }
    },
    show: (t) => details(t.id),
    open: (mode, id) => {
      void call('open', { mode, id }).catch((e) => toast(message(e)))
    },
    perform: async (id, op) => {
      try {
        await call('action', { op, id })
        if (op === 'remove') details('')
        await reload()
      } catch (err) {
        toast(message(err))
      }
    },
  }
  const shownTasks = data.items.filter((t) => local === (t.platform === 'local'))
  const preview = !!probe.batch
  const isMedia = settings.format === 'mp4' || settings.format === 'mp3'
  const normal = page === 'convert' || page === 'download'
  const aiProps = {
    ai,
    toast,
    refresh: reload,
    settings: () => show('ai'),
    openNote: (id: string, time?: number) => {
      nav('library')
      read({ id, time })
    },
  }
  const fromLink = () => {
    if (!ai.profiles.length) {
      show('ai')
      return
    }
    if (webProbe.batch) webProbe.stop()
    schedule(noteOptions)
    if (settings.format === 'cover') update((prev) => ({ ...prev, format: 'mp4' }))
    nav('download')
    fold(false)
    window.requestAnimationFrame(() => input.current?.focus({ preventScroll: true }))
    if (!text.trim()) {
      void Promise.resolve(clipboardText())
        .then(async (value) => {
          const links = value?.trim() ? await call<string[]>('links', { text: value }) : []
          if (links.length) write((current) => current || links.join('\n'))
        })
        .catch(() => {})
    }
    toast('确认链接并解析，下载完成后将自动总结')
  }
  const results = {
    jobs: ai.jobs,
    tasks: data.items,
    openNote: aiProps.openNote,
    openTask: ops.show,
    focusLink: () => {
      nav('download')
      fold(false)
      window.requestAnimationFrame(() => input.current?.focus({ preventScroll: true }))
    },
  }
  const search = () => show('search')
  return (
    <WallpaperProvider>
      <Sidebar
        {...results}
        page={page}
        navigate={nav}
        engine={data.engine}
        error={error}
        counts={{
          download: data.items.filter((t) => t.platform !== 'local' && active(t.status)).length,
          convert: data.items.filter((t) => t.platform === 'local' && active(t.status)).length,
          summary: ai.jobs.filter((j) => ['running', 'queued', 'waiting'].includes(j.status)).length,
        }}
        phoneOn={phoneOn}
        preferences={openPreferences}
        aiSettings={aiProps.settings}
        search={search}
        toast={toast}
      />
      <WorkspaceMain>
        <WindowBar search={search} toast={toast} />
        <div ref={sheet} className="workspace" key={page}>
          {normal && (
            <section
              className={'studio' + (preview ? ' previewing' : '') + (folded ? ' folded' : '')}
              data-layout={local ? 'convert' : split ? 'split' : 'rows'}
              aria-labelledby="page-heading"
            >
              <div className="history-top">
                <div className="source-heading">
                  <h1 id="page-heading">{local ? '格式转换' : '视频下载'}</h1>
                  {!local && !folded && (
                    <div className="sites" role="group" aria-label="可解析的视频来源">
                      {sites.map((site) => (
                        <SiteMark site={site} key={site} label={false} />
                      ))}
                      <SiteMark site="web" label={false} />
                    </div>
                  )}
                </div>
                <div className="inline home-tools">
                  {!local && !folded && (
                    <div className="view-switch layout-switch" role="group" aria-label="下载页布局">
                      <button
                        aria-label="上下布局"
                        title="上下布局"
                        aria-pressed={!split}
                        onClick={() => layout(false)}
                      >
                        <Rows2 aria-hidden="true" size={16} />
                      </button>
                      <button
                        aria-label="左右布局"
                        title="左右布局"
                        aria-pressed={split}
                        onClick={() => layout(true)}
                      >
                        <Columns2 aria-hidden="true" size={16} />
                      </button>
                    </div>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    className="header-folder"
                    onClick={() => ops.open('directory')}
                    title={settings.directory || '打开默认保存文件夹'}
                  >
                    <Icon name="folder-open" size={16} />
                    打开目录
                  </Button>
                  <span className="vertical-line" />
                  <GlyphButton
                    title={folded ? '展开输入区' : '收起输入区'}
                    icon={folded ? 'panel-top-open' : 'panel-top-close'}
                    size={17}
                    onClick={() => fold((v) => !v)}
                  />
                </div>
              </div>
              <div className="editor" hidden={folded} data-scanning={probe.busy || (!local && reading)}>
                {!local ? (
                  <div className="composer">
                    <label htmlFor="links" className="visually-hidden">
                      视频链接
                    </label>
                    <div className={'link-box' + (issue ? ' invalid' : '')}>
                      <div className="link-input">
                        <Icon name="link-2" size={18} />
                        <Textarea
                          id="links"
                          ref={input}
                          rows={2}
                          placeholder="粘贴视频链接、分享文案或 BV 号，多个链接可换行输入"
                          maxLength={1000000}
                          value={text}
                          readOnly={saving || reading}
                          spellCheck={false}
                          onChange={(e) => edit(e.target.value)}
                          aria-invalid={!!issue}
                          aria-describedby={issue ? 'links-error' : undefined}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) {
                              e.preventDefault()
                              if (!saving && !reading) void analyze()
                            }
                          }}
                        />
                      </div>
                      <div className="composer-foot">
                        <Button
                          className="paste"
                          variant="outline"
                          size="sm"
                          type="button"
                          disabled={saving || reading}
                          onClick={paste}
                        >
                          <Icon name="clipboard-paste" size={15} />
                          粘贴链接
                        </Button>
                        {text ? (
                          <button
                            type="button"
                            className="text-button clear-links"
                            disabled={saving || reading}
                            onClick={() => {
                              edit('')
                              schedule(undefined)
                              input.current?.focus()
                            }}
                          >
                            清空
                          </button>
                        ) : (
                          <KbdGroup aria-hidden="true">
                            <Kbd>Ctrl</Kbd>
                            <Kbd>V</Kbd>
                          </KbdGroup>
                        )}
                      </div>
                    </div>
                    {issue && (
                      <p id="links-error" className="error-line" role="alert">
                        {issue}
                      </p>
                    )}
                  </div>
                ) : (
                  <button type="button" className="file-drop" onClick={selectFiles}>
                    <span className="drop-symbol">
                      <Icon name={files.length ? 'files' : 'file-up'} size={23} />
                    </span>
                    <span className="drop-copy">
                      <strong>
                        {files.length === 1
                          ? basename(files[0])
                          : files.length
                            ? '已选择 ' + files.length + ' 个文件'
                            : '拖放文件到这里，或点击选择'}
                      </strong>
                      <span>{files.length ? '点击重新选择' : '支持 MP4、MKV、MOV、WebM、SRT 等'}</span>
                    </span>
                    <span className="btn btn--primary">
                      <Icon name="plus" size={16} />
                      {files.length ? '重新选择文件' : '选择本地文件'}
                    </span>
                  </button>
                )}
                <div className="output-fields">
                  <MediaFields local={local} settings={settings} change={change} available={available} />
                  <Directory path={settings.directory} choose={folder} />
                </div>
                <div className="editor-bottom">
                  <div className="editor-options">
                    {!local ? (
                      <div className="extras">
                        {isMedia && (
                          <>
                            <Checkbox checked={settings.cover} set={(v) => change({ cover: v })}>
                              保存封面
                            </Checkbox>
                            <Checkbox checked={settings.subtitles} set={(v) => change({ subtitles: v })}>
                              下载字幕
                            </Checkbox>
                          </>
                        )}
                        <Checkbox
                          checked={playlist}
                          set={(v) => {
                            expand(v)
                            webProbe.stop()
                          }}
                        >
                          展开合集<span className="optional"> / 分 P</span>
                        </Checkbox>
                        {cookie && (
                          <span className="credential" title="凭据只用于对应平台">
                            <Icon name="shield-check" size={15} />
                            已选凭据
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="assurance">
                        <Icon name="hard-drive" size={15} />
                        本机处理，保留原文件
                      </span>
                    )}
                    {settings.format === 'srt' && <Translate value={translation} set={translate} />}
                  </div>
                </div>
                {!local && (
                  <Button
                    className="primary-action"
                    size="lg"
                    variant={preview && !probe.busy ? 'outline' : 'default'}
                    disabled={saving || reading}
                    onClick={analyze}
                    aria-busy={reading || probe.busy}
                    aria-keyshortcuts="Control+Enter"
                    title="Ctrl + Enter"
                  >
                    {probe.busy ? (
                      <>
                        <Icon name="square" size={15} />
                        停止解析
                      </>
                    ) : (
                      <>
                        {reading ? '正在读取' : preview ? '重新解析' : '解析链接'}
                        <Icon
                          name={reading ? 'loader-circle' : 'arrow-right'}
                          className={reading ? 'spin' : 'arrow-move'}
                          size={17}
                        />
                        {!reading && !preview && (
                          <span className="parse-shortcut" aria-hidden="true">
                            Ctrl + Enter
                          </span>
                        )}
                      </>
                    )}
                  </Button>
                )}
              </div>
              <section className="desk" aria-label={preview ? '待处理项目' : local ? '转换任务' : '下载任务'}>
                <div hidden={preview} className="desk-content">
                  <Board
                    key={page}
                    tasks={shownTasks}
                    ops={ops}
                    local={local}
                    filter={queueFilters[page]}
                    setFilter={changeQueueFilter}
                    toHistory={() => nav('history')}
                  />
                </div>
                {preview && (
                  <Preview
                    probe={probe}
                    back={() => {
                      probe.stop()
                      if (local) setFiles([])
                      else schedule(undefined)
                    }}
                    start={start}
                    retry={() => (local ? inspectFiles(files) : void analyze())}
                    format={settings.format}
                    quality={settings.quality}
                    onQuality={(quality) => change({ quality })}
                    disabled={!available.length}
                    saving={saving}
                    analysis={
                      !local &&
                      settings.format !== 'cover' && (
                        <div className="on-download">
                          <div className="ai-row">
                            <Checkbox
                              checked={!!requested}
                              set={(on) => {
                                if (on && !ai.settings.profile) {
                                  show('ai')
                                  return
                                }
                                schedule(on)
                              }}
                            >
                              下载后总结
                            </Checkbox>
                            <button className="text-button" onClick={() => show('ai')}>
                              <Icon name="sliders-horizontal" size={15} />
                              AI 设置
                            </button>
                          </div>
                          {!!requested && (
                            <p className="ai-help">
                              {ai.profiles.find((p) => p.id === usePlan.profile)?.name} · 发送
                              {describe(usePlan, ai.settings)}，可能计费。
                              {isMedia && ['auto', 'subtitle'].includes(usePlan.mode)
                                ? '将尝试同时保存字幕。'
                                : ''}
                            </p>
                          )}
                        </div>
                      )
                    }
                  />
                )}
              </section>
            </section>
          )}
          {page === 'history' && <History tasks={data.items} ops={ops} />}
          {page === 'summary' && (
            <AIWork
              {...aiProps}
              tasks={data.items}
              sources={materials}
              setSources={setMaterials}
              change={(patch) => override((prev) => ({ ...prev, ...patch }))}
              options={noteOptions}
              link={fromLink}
              library={() => nav('library')}
            />
          )}
          {page === 'library' && !reader && <Library {...aiProps} create={() => nav('summary')} />}
          {page === 'library' && reader && (
            <Reader
              {...aiProps}
              key={reader.id}
              id={reader.id}
              time={reader.time}
              back={() => read(undefined)}
            />
          )}
        </div>
      </WorkspaceMain>
      {error && (
        <div className="service-error" role="alert">
          <Icon name="circle-alert" size={18} />
          {error}
          <button className="text-button" onClick={reload}>
            重试连接
          </button>
        </div>
      )}
      {!dialog && !focused && (
        <ComponentNotice
          active={
            webProbe.busy ||
            fileProbe.busy ||
            data.items.some((t) => active(t.status)) ||
            ai.jobs.some(aiPending)
          }
          open={() => openPreferences('parts')}
        />
      )}
      {dialog === 'prefs' && (
        <Preferences
          initialTab={preferenceTab}
          indicate={indicate}
          settings={data.settings || defaults}
          versions={data.versions}
          cookie={cookie}
          save={save}
          close={close}
          refresh={reload}
          ai={aiProps.settings}
        />
      )}
      {dialog === 'search' && <WorkspaceSearch data={results} close={close} />}
      {dialog === 'ai' && <AISettings {...aiProps} close={close} />}
      {focused && <TaskDetails task={focused} ops={ops} close={close} />}
      {tip &&
        createPortal(
          <div className="toast" role="status" onClick={() => say('')}>
            {tip}
          </div>,
          ((dialog || focused || page === 'library' || page === 'summary') &&
            Array.from(document.querySelectorAll('dialog[open]')).at(-1)) ||
            document.body,
        )}
      {drag && (
        <div className="drag-overlay">
          <Icon name="upload" size={38} />
          {page === 'summary' ? '松开鼠标，添加总结素材' : '松开鼠标，添加到本地转换'}
        </div>
      )}
    </WallpaperProvider>
  )
}
