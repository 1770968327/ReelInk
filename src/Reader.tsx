import { useEffect, useMemo, useRef, useState } from 'react'
import { convertFileSrc } from '@tauri-apps/api/core'
import { call, chooseFolder, copyText } from './api'
import { date, duration, message } from './model'
import { entries, sources, styles, type AIProps, type Note } from './ai'
import { Checkbox, Dialog, GlyphButton, Icon, Select, SiteMark } from './control'
import { Discussion, Favorite } from './Library'
import { Confirm } from './AIWork'
import { activeAppearance } from './typography'

const tabNames = { summary: '概览', chapters: '章节', transcript: '原文', mindmap: '思维导图', ask: '问答' }
const outputs = { md: 'Markdown 文档', pdf: 'PDF 文档', txt: '纯文本 TXT' }
function ExportNote({ note, close, toast }: { note: Note; close: () => void; toast: (s: string) => void }) {
  const [kind, setKind] = useState<keyof typeof outputs>('md')
  const [transcript, set] = useState(false)
  const [busy, save] = useState(false)
  const [error, fail] = useState('')
  const [result, done] = useState('')
  async function write() {
    save(true)
    fail('')
    try {
      const directory = await chooseFolder()
      if (directory)
        done(
          await call<string>('ai.export', {
            id: note.id,
            kind,
            transcript,
            directory,
            ...(kind === 'pdf'
              ? { typeface: activeAppearance().typeface, theme: activeAppearance().theme }
              : {}),
          }),
        )
    } catch (e) {
      fail(message(e))
    } finally {
      save(false)
    }
  }
  return (
    <Dialog title={result ? '已导出笔记' : '导出笔记'} close={close}>
      {result ? (
        <>
          <p className="dialog-desc file-result">{result}</p>
          <div className="dialog-foot">
            <button
              className="btn btn--secondary"
              onClick={() =>
                void copyText(result)
                  .then(() => toast('已复制文件路径'))
                  .catch(() => toast('无法访问剪贴板'))
              }
            >
              复制路径
            </button>
            <button className="btn btn--primary" onClick={close}>
              完成
            </button>
          </div>
        </>
      ) : (
        <>
          <Select label="导出格式" value={kind} options={entries(outputs)} change={setKind} />
          {note.segments.length > 0 && (
            <Checkbox checked={transcript} set={set}>
              附上完整原文
            </Checkbox>
          )}
          <p className="ai-help">
            包含摘要、要点、章节、思维导图与个人笔记。
            {note.frames.length > 0 &&
              (kind === 'md'
                ? '请将同目录下的配图文件夹与文档一同保留。'
                : kind === 'pdf'
                  ? 'PDF 包含关键画面。'
                  : '仅保留画面说明。')}
          </p>
          {error && (
            <p className="error-line" role="alert">
              {error}
            </p>
          )}
          <div className="dialog-foot">
            <button className="btn btn--secondary" onClick={close}>
              取消
            </button>
            <button className="btn btn--primary" onClick={write} disabled={busy}>
              {busy ? '正在导出…' : '选择文件夹'}
            </button>
          </div>
        </>
      )}
    </Dialog>
  )
}

function Edit({
  note,
  close,
  saved,
}: {
  note: Note
  close: () => void
  saved: (title: string, memo: string) => void
}) {
  const [title, rename] = useState(note.title)
  const [memo, set] = useState(note.memo)
  const [error, fail] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      await call('ai.edit', { id: note.id, title: title.trim(), memo })
      saved(title.trim(), memo)
    } catch (e) {
      fail(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog title="编辑笔记" close={close} large>
      <div className="settings-scroll ai-fields">
        <div className="ai-field">
          <label>
            <span className="label">笔记标题</span>
            <input autoFocus value={title} onChange={(e) => rename(e.target.value)} maxLength={180} />
          </label>
        </div>
        <div className="ai-field">
          <label>
            <span className="label">个人笔记</span>
            <textarea
              rows={8}
              value={memo}
              onChange={(e) => set(e.target.value)}
              maxLength={50000}
              placeholder="记录自己的想法、补充或待办事项…"
            />
          </label>
        </div>
        <p className="ai-help">个人笔记只保存到本机，导出文档时会附上。</p>
      </div>
      {error && <p className="error-line">{error}</p>}
      <div className="dialog-foot">
        <button className="btn btn--secondary" onClick={close}>
          取消
        </button>
        <button className="btn btn--primary" disabled={!title.trim() || busy} onClick={save}>
          保存修改
        </button>
      </div>
    </Dialog>
  )
}

function stamp(rows: { start: number }[], index: number) {
  const t = rows[index].start
  const exact = [rows[index - 1], rows[index + 1]].some(
    (x) => x && Math.floor(x.start) === Math.floor(t) && x.start !== t,
  )
  return duration(t) + (exact ? '.' + String(Math.floor(t * 1000) % 1000).padStart(3, '0') : '')
}
function Timeline({
  note,
  showTime,
  go,
  initial,
}: {
  note: Note
  showTime: boolean
  go: (v: number) => void
  initial?: number
}) {
  const [query, set] = useState('')
  const [page, to] = useState(0)
  const term = query.trim().toLowerCase()
  const rows = useMemo(
    () => (term ? note.segments.filter((row) => row.text.toLowerCase().includes(term)) : note.segments),
    [note.segments, term],
  )
  const size = 80
  const pages = Math.ceil(rows.length / size)
  const target = useMemo(
    () => (initial === undefined ? -1 : rows.findLastIndex((r) => r.start <= initial)),
    [initial, rows],
  )
  const body = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (target >= 0) to(Math.floor(target / size))
  }, [target])
  useEffect(() => {
    const area = body.current
    if (!area) return
    const hit = area.querySelector<HTMLElement>('.target-segment')
    area.scrollTop = hit ? Math.max(0, hit.offsetTop - 24) : 0
  }, [page, target, term])
  return (
    <div className="transcript">
      <label className="search-box ai-filter">
        <Icon name="search" size={17} />
        <input
          type="search"
          aria-label="查找原文"
          placeholder="搜索原文中的词句"
          value={query}
          onChange={(e) => {
            set(e.target.value)
            to(0)
          }}
        />
        <small>{rows.length} 条</small>
      </label>
      <div className="flex-scroll segments" ref={body}>
        {rows.slice(page * size, page * size + size).map((row, i) => (
          <div className={page * size + i === target ? 'target-segment' : ''} key={page * size + i}>
            {showTime && (
              <button className="timestamp" onClick={() => go(row.start)}>
                {stamp(rows, page * size + i)}
              </button>
            )}
            <p>{row.text}</p>
          </div>
        ))}
        {!rows.length && (
          <p className="ai-help">
            {!note.segments.length ? '本次分析仅使用画面，没有原文。' : '没有找到相符的内容。'}
          </p>
        )}
      </div>
      {pages > 1 && (
        <div className="ai-row">
          <button className="text-button" disabled={!page} onClick={() => to(page - 1)}>
            上一页
          </button>
          <small>
            {page + 1} / {pages}
          </small>
          <button className="text-button" disabled={page + 1 >= pages} onClick={() => to(page + 1)}>
            下一页
          </button>
        </div>
      )}
    </div>
  )
}

function Points({ title, items }: { title: string; items: string[] }) {
  return items.length ? (
    <>
      <h3>{title}</h3>
      <ul>
        {items.map((text, i) => (
          <li key={i}>{text}</li>
        ))}
      </ul>
    </>
  ) : null
}

export function Reader(props: AIProps & { id: string; time?: number; back: () => void }) {
  const { ai, id, time, back, toast, refresh } = props
  const job = ai.jobs.find((j) => j.id === id)
  const [note, show] = useState<Note>()
  const [tab, select] = useState<keyof typeof tabNames>('summary')
  const [dialog, set] = useState<'' | 'export' | 'edit' | 'remove'>('')
  const [url, play] = useState('')
  const [images, setImages] = useState<Record<string, string>>({})
  const [problem, warn] = useState('')
  const [error, fail] = useState('')
  const [jump, setJump] = useState(time)
  const player = useRef<HTMLVideoElement>(null)
  const [clock, clockTo] = useState(0)
  useEffect(() => {
    let current = true
    call<Note>('ai.note', { id })
      .then((n) => {
        if (!current) return
        show(n)
        if (n.playable)
          void call<string>('ai.media', { id })
            .then((path) => {
              if (current) play(convertFileSrc(path))
            })
            .catch((e) => {
              if (current) warn(message(e))
            })
        if (n.frames.length)
          void call<Record<string, string>>('ai.images', { id })
            .then((img) => {
              if (current) setImages(img)
            })
            .catch((e) => {
              if (current) toast(message(e))
            })
        if (time !== undefined && !n.playable) select(n.segments.length ? 'transcript' : 'chapters')
      })
      .catch((e) => {
        if (current) fail(message(e))
      })
    return () => {
      current = false
    }
  }, [id, time, toast])
  const close = () => set('')
  const remove = async () => {
    try {
      await call('ai.action', { id, op: 'remove' })
      back()
      await refresh()
      toast('笔记已删除，原文件已保留')
    } catch (e) {
      toast(message(e))
    }
  }
  const [readingOnly, focus] = useState(false)
  const seek = (v: number) => {
    focus(false)
    const video = player.current
    setJump(v)
    if (video && !problem) {
      video.currentTime = v
      void video.play().catch(() => toast('已定位，请在播放器中点击播放'))
    } else if (note?.segments.length) {
      select('transcript')
    } else toast('原文件无法播放，可在章节中查看画面说明')
  }
  const copy = async (text: string) => {
    try {
      await copyText(text)
      toast('已复制到剪贴板')
    } catch {
      toast('无法访问剪贴板')
    }
  }
  const timed = note?.timing !== 'none' || !!note?.frames.length
  const activeChapter = note?.chapters.findLastIndex((c) => c.start <= clock)
  return (
    <section className="ai-view wrap reader pane-in" data-reading={readingOnly}>
      <div className="ai-row reader-tools">
        <button className="text-button" onClick={back}>
          <Icon name="arrow-left" size={16} />
          返回知识库
        </button>
        {readingOnly && note && <strong className="reader-subject">{note.title}</strong>}
        {job && note && (
          <div className="inline">
            <GlyphButton
              title={readingOnly ? '显示视频和笔记信息' : '专注阅读'}
              icon={readingOnly ? 'minimize-2' : 'maximize-2'}
              onClick={() => {
                if (!readingOnly) player.current?.pause()
                focus(!readingOnly)
              }}
            />
            <Favorite job={job} {...props} />
            <GlyphButton title="编辑笔记" icon="pencil" onClick={() => set('edit')} />
            <GlyphButton title="删除笔记" icon="trash-2" onClick={() => set('remove')} />
            <button className="btn btn--secondary" onClick={() => set('export')}>
              <Icon name="file-down" size={16} />
              导出笔记
            </button>
          </div>
        )}
      </div>
      {!note ? (
        <p className={error ? 'error-line' : 'ai-help'}>{error || '正在读取笔记…'}</p>
      ) : (
        <div className="reader-body">
          <aside className="origin flex-scroll" hidden={readingOnly}>
            {!!url && !problem && (
              <video
                ref={player}
                className={/\.(mp3|wav|m4a|aac|ogg|flac|wma|opus)$/i.test(url) ? 'audio-only' : ''}
                controls
                playsInline
                preload="metadata"
                src={url}
                onTimeUpdate={(e) => clockTo(e.currentTarget.currentTime)}
                onLoadedMetadata={(e) => {
                  if (jump !== undefined) e.currentTarget.currentTime = jump
                }}
                onError={() => warn('此编码暂不支持内嵌播放，可转换为 MP4 后查看。')}
              />
            )}
            {problem && <p className="notice">{problem}</p>}
            <div className="note-byline">
              <SiteMark site={note.platform} />
              <span>{date(note.createdAt)}</span>
              {note.duration > 0 && <span>{duration(note.duration)}</span>}
            </div>
            <h1>{note.title}</h1>
            {!!note.tags.length && (
              <div className="note-tags">
                {note.tags.map((t) => (
                  <span key={t}>#{t}</span>
                ))}
              </div>
            )}
            <dl className="origin-meta">
              <dt>素材</dt>
              <dd>{note.sourceTitle}</dd>
              <dt>分析</dt>
              <dd>
                {styles[note.style]} ·{' '}
                {note.source === 'speech' && note.localSpeech
                  ? '本机语音转写'
                  : note.source && sources[note.source]}
                {note.frames.length && note.source !== 'visual' ? ' + 画面' : ''}
              </dd>
              <dt>模型</dt>
              <dd>
                {note.provider} · {note.model}
              </dd>
            </dl>
            {note.sourceUrl && (
              <button className="text-button" onClick={() => copy(note.sourceUrl)}>
                <Icon name="link" size={15} />
                复制原视频链接
              </button>
            )}
            {note.warning && <p className="ai-help memo-warning">{note.warning}</p>}
            {note.timing === 'chunk' && <p className="ai-help">转写服务只提供分段时间，时间码为近似值。</p>}
            <p className="ai-help">内容由 AI 生成，请结合原始素材核对。</p>
          </aside>
          <div className="reader-pages">
            <nav className="note-tabs" aria-label="笔记内容">
              {entries(tabNames).map(({ value, label }) => (
                <button key={value} aria-current={tab === value || undefined} onClick={() => select(value)}>
                  {label}
                </button>
              ))}
            </nav>
            {tab === 'ask' ? (
              <Discussion
                {...props}
                notes={[note]}
                initial={note.chat}
                onChat={(chat) => show((n) => n && { ...n, chat })}
                jump={(c) => seek(c.start)}
              />
            ) : tab === 'transcript' ? (
              <Timeline note={note} showTime={timed} go={seek} initial={jump} />
            ) : (
              <article key={tab} className="flex-scroll note-page pane-in">
                {tab === 'summary' && (
                  <>
                    <div className="ai-row">
                      <h2>内容摘要</h2>
                      <GlyphButton
                        title="复制摘要和要点"
                        icon="copy"
                        size={16}
                        onClick={() => copy([note.summary, ...note.points].join('\n'))}
                      />
                    </div>
                    <p>{note.summary}</p>
                    <Points title="核心要点" items={note.points} />
                    <Points title="行动建议" items={note.actions} />
                    <div className="ai-row memo-head">
                      <h3>个人笔记</h3>
                      <button className="text-button blue-link" onClick={() => set('edit')}>
                        {note.memo ? '修改' : '添加'}
                      </button>
                    </div>
                    {note.memo && <p>{note.memo}</p>}
                  </>
                )}
                {tab === 'chapters' && (
                  <>
                    <h2>章节目录</h2>
                    {note.chapters.map((chapter, i) => (
                      <div key={i} className={'chapter' + (i === activeChapter && url ? ' current' : '')}>
                        {timed && (
                          <button className="timestamp" onClick={() => seek(chapter.start)}>
                            {stamp(note.chapters, i)}
                          </button>
                        )}
                        <div>
                          <h3>{chapter.title}</h3>
                          <p>{chapter.body}</p>
                        </div>
                      </div>
                    ))}
                    {note.frames.length > 0 && (
                      <>
                        <h2>关键画面</h2>
                        <div className="frames">
                          {note.frames.map((f) => (
                            <figure key={f.file}>
                              <button className="frame" onClick={() => seek(f.start)} title="定位到此画面">
                                {images[f.file] && (
                                  <img src={images[f.file]} alt={f.caption || '关键画面'} loading="lazy" />
                                )}
                                <span>{duration(f.start)}</span>
                              </button>
                              <figcaption>{f.caption}</figcaption>
                            </figure>
                          ))}
                        </div>
                      </>
                    )}
                  </>
                )}
                {tab === 'mindmap' && (
                  <div className="mindmap">
                    <h2>{note.title}</h2>
                    <div className="branches">
                      {note.mindmap.map((branch, i) => (
                        <details open key={i}>
                          <summary>
                            <Icon name="chevron-right" size={16} />
                            {branch.title}
                          </summary>
                          {branch.children.map((s, j) => (
                            <p key={j}>{s}</p>
                          ))}
                        </details>
                      ))}
                    </div>
                  </div>
                )}
              </article>
            )}
          </div>
        </div>
      )}
      {dialog === 'export' && note && <ExportNote note={note} close={close} toast={toast} />}
      {dialog === 'edit' && note && (
        <Edit
          note={note}
          close={close}
          saved={(title, memo) => {
            show({ ...note, title, memo })
            close()
            void refresh()
            toast('笔记已保存')
          }}
        />
      )}
      {dialog === 'remove' && (
        <Confirm
          title="删除这篇笔记？"
          body="摘要、原文、个人笔记、关键画面和问答记录会一起删除。已保存的视频不会受到影响。"
          accept={remove}
          close={close}
          label="删除笔记"
        />
      )}
    </section>
  )
}
