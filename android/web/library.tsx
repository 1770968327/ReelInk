import { useEffect, useRef, useState } from 'react'
import {
  ArrowDownToLine,
  ArrowUpFromLine,
  BookOpen,
  Check,
  ChevronRight,
  Copy,
  FileDown,
  Image as ImageIcon,
  LoaderCircle,
  MessageCircle,
  PencilLine,
  Search,
  Send,
  Star,
  Trash2,
} from 'lucide-react'
import { sources, styles, type Note } from '../../src/ai'
import { date, duration } from '../../src/model'
import { call, describeError } from './bridge'
import { Choice, Input, type Profile } from './aiSettings'
import { Empty, IconButton, Sheet, Tick } from './ui'

export type RecordNote = Note & { origin?: string; remoteId?: string; remoteAt?: number; peer?: string }
type PageProps = { toast: (msg: string) => void }
type Listing = Pick<
  RecordNote,
  'id' | 'updatedAt' | 'createdAt' | 'snippet' | 'title' | 'tags' | 'style' | 'favorite' | 'source' | 'origin'
>

export function Library({
  toast,
  read,
  version,
  computer,
}: PageProps & { read: (id: string) => void; version: string; computer?: Listing[] }) {
  const [data, show] = useState<Listing[] | null>(null)
  const [q, query] = useState('')
  const [star, only] = useState(false)
  const [page, max] = useState(30)
  const live = useRef(computer)
  live.current = computer
  useEffect(() => {
    let obsolete = false
    const timer = setTimeout(
      () => {
        const list = live.current
        const result = list
          ? q.trim()
            ? call<string[]>('pc.ai.search', { query: q.trim() }).then((keys) => {
                const ids = new Set(keys)
                return list.filter((t) => ids.has(t.id))
              })
            : Promise.resolve(list)
          : call<Listing[]>('notes', { query: q })
        result
          .then((v) => {
            if (!obsolete) show(v)
          })
          .catch((e) => {
            if (!obsolete) {
              show([])
              toast(describeError(e))
            }
          })
      },
      q ? 210 : 0,
    )
    return () => {
      obsolete = true
      clearTimeout(timer)
    }
  }, [q, toast, version])
  const rows = (data || []).filter((n) => !star || n.favorite)
  return (
    <section className="library">
      <div className="section-heading">
        <h1>
          {computer ? '电脑知识库' : '知识库'}
          {data && <em>{rows.length}</em>}
        </h1>
        <button className={'link' + (star ? ' starred' : '')} aria-pressed={star} onClick={() => only(!star)}>
          <Star />
          只看收藏
        </button>
      </div>
      <label className="search">
        <Search />
        <input
          type="search"
          placeholder="搜索标题、正文、标签或个人笔记"
          value={q}
          maxLength={computer ? 160 : 200}
          onChange={(e) => {
            query(e.target.value)
            max(30)
          }}
        />
      </label>
      <div className="note-list">
        {rows.slice(0, page).map((n) => (
          <button key={n.id} className="card note-blurb" onClick={() => read(n.id)}>
            <span className="note-head">
              <b>{n.title}</b>
              {n.favorite && <Star className="filled" />}
              <ChevronRight />
            </span>
            {n.snippet && <span className="snippet">{n.snippet}</span>}
            <small>
              {styles[n.style] || '笔记'} ·{' '}
              {n.origin === 'desktop' ? '来自电脑' : n.source ? sources[n.source] : '本机'} ·{' '}
              {date(n.createdAt)}
            </small>
            {n.tags?.length > 0 && (
              <span className="tags">
                {n.tags.slice(0, 4).map((t, i) => (
                  <span key={i}>{t}</span>
                ))}
              </span>
            )}
          </button>
        ))}
      </div>
      {!data ? (
        <p className="hint">正在读取笔记…</p>
      ) : (
        rows.length === 0 && (
          <Empty
            icon={BookOpen}
            title={q ? '未找到相关笔记' : star ? '暂无收藏' : '第一篇笔记，从视频开始'}
            body={
              q
                ? '试试其他关键词'
                : star
                  ? '打开一篇笔记，点击星标即可收藏'
                  : '在「AI 总结」创建笔记后，就能在这里离线阅读'
            }
          />
        )
      )}
      {page < rows.length && (
        <button className="more" onClick={() => max(page + 30)}>
          查看更多
        </button>
      )}
    </section>
  )
}
function clock(t: number) {
  const v = Math.max(0, Math.round(t * 1000))
  return (
    [Math.floor(v / 3600000), Math.floor(v / 60000) % 60, Math.floor(v / 1000) % 60]
      .map((n) => String(n).padStart(2, '0'))
      .join(':') +
    ',' +
    String(v % 1000).padStart(3, '0')
  )
}
export function serialize(n: RecordNote, fmt: string) {
  if (fmt === 'srt')
    return n.segments
      .filter((s) => s.text.trim() && Number.isFinite(s.start) && s.end > s.start)
      .map((s, i) => [i + 1, clock(s.start) + ' --> ' + clock(s.end), s.text.trim(), ''].join('\r\n'))
      .join('\r\n')
  const lines = [(fmt === 'md' ? '# ' : '') + n.title, '', n.summary]
  const header = (v: string) => lines.push('', (fmt === 'md' ? '## ' : '') + v, '')
  if (n.tags?.length) lines.push('', n.tags.map((v) => '#' + v).join('  '))
  if (n.points?.length) {
    header('核心要点')
    n.points.forEach((s) => lines.push('- ' + s))
  }
  if (n.chapters?.length) {
    header('章节')
    n.chapters.forEach((c) => lines.push(duration(c.start) + ' ' + c.title, c.body, ''))
  }
  if (n.actions?.length) {
    header('行动项')
    n.actions.forEach((s) => lines.push('- ' + s))
  }
  if (n.mindmap?.length) {
    header('知识结构')
    n.mindmap.forEach((b) => lines.push('- ' + b.title, ...b.children.map((s) => '  - ' + s)))
  }
  if (n.frames?.length) {
    header('画面说明')
    n.frames.forEach((f) => lines.push(duration(f.start) + ' ' + f.caption))
  }
  if (n.memo) {
    header('个人笔记')
    lines.push(n.memo)
  }
  if (n.segments?.length) {
    header('原文')
    n.segments.forEach((s) => lines.push((n.timing === 'none' ? '' : duration(s.start) + ' ') + s.text))
  }
  if (n.chat?.length) {
    header('追问记录')
    n.chat.forEach((m) => lines.push((m.role === 'user' ? '问　' : '答　') + m.content, ''))
  }
  return lines.join('\n')
}
const tabs = ['笔记', '原文', '追问', '编辑'] as const
type Tab = (typeof tabs)[number] | '导出' | '删除' | '同步'
function Outline({ n, remote }: { n: RecordNote; remote: boolean }) {
  const [selected, image] = useState('')
  const [err, fail] = useState('')
  const [src, display] = useState('')
  useEffect(() => {
    let abort = false
    display('')
    fail('')
    if (selected)
      call<string>(remote ? 'pc.ai.image' : 'note.image', { id: n.id, file: selected })
        .then((v) => {
          if (!abort) {
            display(v)
            if (!v) fail('此笔记仅保留画面说明。')
          }
        })
        .catch((e) => {
          if (!abort) fail(describeError(e))
        })
    return () => {
      abort = true
    }
  }, [selected, n.id, remote])
  return (
    <article className="prose">
      <p>{n.summary}</p>
      {n.tags?.length > 0 && (
        <span className="tags">
          {n.tags.map((s, i) => (
            <span key={i}>{s}</span>
          ))}
        </span>
      )}
      {n.points?.length > 0 && (
        <>
          <h3>核心要点</h3>
          <ul>
            {n.points.map((v, i) => (
              <li key={i}>{v}</li>
            ))}
          </ul>
        </>
      )}
      {n.chapters?.length > 0 && (
        <>
          <h3>章节</h3>
          {n.chapters.map((c, i) => (
            <div className="chapter" key={i}>
              {n.timing !== 'none' && <time>{duration(c.start)}</time>}
              <b>{c.title}</b>
              <p>{c.body}</p>
            </div>
          ))}
        </>
      )}
      {n.actions?.length > 0 && (
        <>
          <h3>行动项</h3>
          <ul>
            {n.actions.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </>
      )}
      {n.mindmap?.length > 0 && (
        <>
          <h3>知识结构</h3>
          {n.mindmap.map((b, i) => (
            <details key={i}>
              <summary>{b.title}</summary>
              <ul>
                {b.children?.map((s, j) => (
                  <li key={j}>{s}</li>
                ))}
              </ul>
            </details>
          ))}
        </>
      )}
      {n.frames?.length > 0 && (
        <>
          <h3>关键画面</h3>
          {n.frames.map((f, i) => (
            <section key={i}>
              <button
                className="frame"
                onClick={() => image(selected === f.file ? '' : f.file)}
                disabled={!f.file}
              >
                <ImageIcon />
                <time>{duration(f.start)}</time>
                {f.caption}
              </button>
              {f.file &&
                selected === f.file &&
                (src ? (
                  <img className="still" src={src} alt={f.caption} />
                ) : (
                  <p className="hint">{err || '正在载入…'}</p>
                ))}
            </section>
          ))}
        </>
      )}
      {n.memo && (
        <>
          <h3>个人笔记</h3>
          <p>{n.memo}</p>
        </>
      )}
      {n.warning && <div className="notice-note">{n.warning}</div>}
    </article>
  )
}

function Transcript({ n }: { n: RecordNote }) {
  const [q, search] = useState('')
  const [limit, load] = useState(48)
  const rows = (n.segments || []).filter((v) => v.text.toLowerCase().includes(q.toLowerCase().trim()))
  return (
    <>
      <label className="search">
        <Search />
        <input
          type="search"
          placeholder="在原文中查找"
          value={q}
          onChange={(e) => {
            search(e.target.value)
            load(48)
          }}
        />
      </label>
      <div className="prose">
        {n.timing === 'chunk' && <p className="hint">时间来自分段转写，为近似值。</p>}
        {rows.slice(0, limit).map((s, i) => (
          <p key={i}>
            {n.timing !== 'none' && <time>{duration(s.start)}</time>}
            {s.text}
          </p>
        ))}
        {!rows.length && <p className="hint">{q ? '未找到匹配内容' : '当前笔记没有字幕或转写原文。'}</p>}
        {limit < rows.length && (
          <button className="more" onClick={() => load(limit + 48)}>
            继续阅读
          </button>
        )}
      </div>
    </>
  )
}

export function Reader({
  id,
  close,
  toast,
  profile,
  changed,
  desktop,
  peer,
}: PageProps & {
  id: string
  close: () => void
  profile: Pick<Profile, 'model'>
  changed: () => void
  desktop?: { profile: string }
  peer?: string
}) {
  const remote = !!desktop
  const [pictures, include] = useState(true)
  const [asCopy, duplicate] = useState(false)
  const [personal, privateFields] = useState(false)
  const [transcript, original] = useState(true)
  const [n, load] = useState<RecordNote>()
  const [tab, change] = useState<Tab>('笔记')
  const [title, rename] = useState('')
  const [memo, edit] = useState('')
  const [err, fail] = useState('')
  const [q, ask] = useState('')
  const [format, exportAs] = useState('md')
  const [busy, wait] = useState('')
  const [discard, confirm] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const linked = !!peer && !!n?.remoteId && peer === n.peer
  const copying = !linked || asCopy
  const dirty = n && (n.title !== title || (n.memo || '') !== memo)
  function accept(value: RecordNote) {
    load(value)
    rename(value.title)
    edit(value.memo || '')
  }
  useEffect(() => {
    let gone = false
    call<RecordNote>(remote ? 'pc.ai.note' : 'note', { id })
      .then((v) => {
        if (!gone) accept(v)
      })
      .catch((e) => {
        if (!gone) fail(describeError(e))
      })
    return () => {
      gone = true
    }
  }, [id, remote])
  function switchTo(t: Tab) {
    if (t !== '编辑' && dirty) {
      fail('请保存修改，或点击「还原」后再离开。')
      return
    }
    change(t)
    fail('')
    body.current?.parentElement?.scrollTo(0, 0)
  }
  function leaving() {
    if (busy && ['sync', 'save'].includes(busy)) return
    if (dirty) {
      confirm(true)
      return
    }
    close()
  }
  async function run(action: string) {
    if (!n || busy) return
    try {
      fail('')
      wait(action)
      if (action === 'copy' || action === 'export') {
        const text = serialize(n, format)
        if (!text) throw new Error('没有可导出的内容。')
        if (action === 'copy') {
          await call('copy', { text })
          toast('已复制到剪贴板')
        } else {
          const folder = await call<string>(remote ? 'pc.export' : 'note.export', {
            id,
            title: n.title,
            text,
            format,
          })
          toast('已保存到 ' + folder)
        }
      } else if (action === 'sync') {
        if (remote) {
          const result = await call<{ exists: boolean }>('pc.cache', { id, pictures })
          toast(result.exists ? '手机已保存此版本' : '已保存到本机知识库')
        } else {
          const value = await call<RecordNote>('pc.publish', {
            id,
            updatedAt: n.updatedAt,
            asCopy: copying,
            personal,
            transcript,
          })
          accept(value)
          toast(copying ? '电脑知识库已新增副本' : '已同步到电脑')
        }
        duplicate(false)
        privateFields(false)
        changed()
        switchTo('笔记')
      } else if (action === 'delete') {
        await call('note.delete', { id })
        changed()
        close()
        toast('已删除这篇笔记')
      } else if (action === 'ask') {
        if (desktop) {
          await call('pc.ai.ask', { ids: [id], question: q.trim(), profile: desktop.profile })
          ask('')
          changed()
          accept(await call<RecordNote>('pc.ai.note', { id }))
        } else {
          accept(await call<RecordNote>('ai.ask', { id, question: q.trim() }))
          ask('')
          changed()
        }
        window.requestAnimationFrame(() => end.current?.scrollIntoView({ block: 'nearest' }))
      } else {
        const updates = action === 'favorite' ? { favorite: !n.favorite } : { title: title.trim(), memo }
        const value = await call<RecordNote>(remote ? 'pc.ai.edit' : 'note.edit', {
          id,
          updatedAt: n.updatedAt,
          ...updates,
        })
        accept(value)
        changed()
        if (action === 'save') {
          change('笔记')
          toast('笔记已保存')
          body.current?.parentElement?.scrollTo(0, 0)
        }
      }
    } catch (e) {
      fail(describeError(e))
    } finally {
      wait('')
    }
  }
  const pending = busy && <LoaderCircle className="spin" />
  const footer = discard ? (
    <div className="inline-confirm">
      <p>放弃尚未保存的修改？</p>
      <div className="buttons">
        <button className="secondary" onClick={() => confirm(false)}>
          返回
        </button>
        <button className="primary red" onClick={close}>
          放弃修改
        </button>
      </div>
    </div>
  ) : tab === '删除' ? (
    <div className="buttons">
      <button className="secondary" onClick={() => switchTo('笔记')}>
        取消
      </button>
      <button className="primary red" disabled={!!busy} onClick={() => run('delete')}>
        {pending || <Trash2 />}确认删除
      </button>
    </div>
  ) : tab === '导出' ? (
    <div className="buttons">
      <button className="secondary" disabled={!!busy} onClick={() => run('copy')}>
        <Copy />
        复制
      </button>
      <button className="primary" disabled={!!busy} onClick={() => run('export')}>
        {pending || <FileDown />}保存到手机
      </button>
    </div>
  ) : tab === '同步' ? (
    <div className="buttons">
      <button className="secondary" disabled={!!busy} onClick={() => switchTo('笔记')}>
        取消
      </button>
      <button className="primary" disabled={!!busy} onClick={() => run('sync')}>
        {pending || (remote ? <ArrowDownToLine /> : <ArrowUpFromLine />)}
        {remote ? '确认保存' : copying ? '确认发送' : '确认同步'}
      </button>
    </div>
  ) : tab === '编辑' ? (
    <div className="buttons">
      <button
        className="secondary"
        disabled={!dirty || !!busy}
        onClick={() => {
          if (n) accept(n)
          fail('')
        }}
      >
        还原
      </button>
      <button className="primary" disabled={!title.trim() || !!busy} onClick={() => run('save')}>
        {pending || <Check />}保存笔记
      </button>
    </div>
  ) : tab === '追问' ? (
    <div className="question">
      <textarea
        placeholder="针对这篇笔记提问"
        value={q}
        maxLength={4000}
        rows={2}
        disabled={!!busy}
        onChange={(e) => ask(e.target.value)}
      />
      <IconButton
        label="发送问题"
        icon={busy ? LoaderCircle : Send}
        extra={busy ? 'loading' : ''}
        onClick={() => run('ask')}
        disabled={!q.trim() || !!busy || !profile.model}
      />
    </div>
  ) : null
  return (
    <Sheet
      title={remote ? '电脑笔记' : '阅读笔记'}
      close={leaving}
      foot={
        (err || footer) && (
          <>
            {err && (
              <p className="err" role="alert">
                {err}
              </p>
            )}
            {footer}
          </>
        )
      }
    >
      {!n ? (
        !err && <p className="hint">正在打开…</p>
      ) : (
        <div className="reader" ref={body}>
          <div className="note-tools">
            <span className="grow">
              <b>{n.title}</b>
              <small>
                {date(n.createdAt)} · {n.model || n.provider || '轻存'}
              </small>
            </span>
            <IconButton
              label={n.favorite ? '取消收藏' : '收藏笔记'}
              extra={n.favorite ? 'starred' : ''}
              icon={Star}
              onClick={() => run('favorite')}
              disabled={!!busy || !!dirty}
            />
            <IconButton label="导出笔记" icon={FileDown} onClick={() => switchTo('导出')} disabled={!!busy} />
          </div>
          <div className="segmented">
            {tabs.map((t) => (
              <button key={t} disabled={!!busy} aria-pressed={t === tab} onClick={() => switchTo(t)}>
                {t}
              </button>
            ))}
          </div>
          {tab === '笔记' ? (
            <>
              {(remote || peer) && (
                <button className="summary-service" onClick={() => switchTo('同步')}>
                  {remote ? '保存到本机知识库' : linked ? '同步到电脑' : '发送到电脑知识库'}
                  {remote ? <ArrowDownToLine /> : <ArrowUpFromLine />}
                </button>
              )}
              <Outline n={n} remote={remote} />
              <div className="tools">
                <button className="link" onClick={() => switchTo('编辑')}>
                  <PencilLine />
                  编辑笔记
                </button>
                <button className="link" onClick={() => switchTo('追问')}>
                  <MessageCircle />
                  继续追问
                </button>
              </div>
            </>
          ) : tab === '原文' ? (
            <Transcript n={n} />
          ) : tab === '追问' ? (
            <>
              <p className="hint">
                {profile.model
                  ? '将通过' +
                    (remote ? '电脑' : '手机') +
                    '的 ' +
                    profile.model +
                    ' 发送问题、相关原文与对话上下文，可能计费。不会发送个人笔记。'
                  : remote
                    ? '请在电脑端配置 AI 连接。'
                    : '请在「我的」中配置手机 AI 服务，之后可以针对笔记提问。'}
              </p>
              {(n.chat || []).map((m, i) => (
                <section className={'chat ' + m.role} key={i}>
                  <small>{m.role === 'user' ? '我' : 'AI 回答'}</small>
                  <p>{m.content}</p>
                  {m.citations?.map((c, j) => (
                    <time key={j}>{duration(c.start)}</time>
                  ))}
                </section>
              ))}
              {busy && <p className="hint">正在生成回答…</p>}
              <div ref={end} />
            </>
          ) : tab === '编辑' ? (
            <div className="stack">
              <Input label="标题" value={title} onChange={rename} max={180} />
              <label className="input-label">
                个人笔记
                <textarea
                  placeholder="记录自己的想法"
                  value={memo}
                  rows={6}
                  maxLength={50000}
                  onChange={(e) => edit(e.target.value)}
                />
              </label>
              {remote ? (
                <p className="hint">保存后会直接更新电脑知识库。</p>
              ) : (
                <button className="link danger" disabled={!!busy} onClick={() => switchTo('删除')}>
                  <Trash2 />
                  删除这篇笔记
                </button>
              )}
            </div>
          ) : tab === '同步' ? (
            <div className="stack">
              {remote ? (
                <>
                  <h3>保存到本机知识库</h3>
                  <p className="hint">
                    在手机上保存当前电脑笔记、原文、个人笔记和追问记录，之后可离线阅读。有更新时会另存一份。
                  </p>
                  {n.frames?.some((f) => f.file) && (
                    <button
                      className="check-option"
                      role="checkbox"
                      aria-checked={pictures}
                      disabled={!!busy}
                      onClick={() => include(!pictures)}
                    >
                      <Tick on={pictures} />
                      同时保存关键画面
                    </button>
                  )}
                </>
              ) : (
                <>
                  <h3>{copying ? '发送到电脑知识库' : '同步到电脑'}</h3>
                  {linked && (
                    <button
                      className="check-option"
                      role="checkbox"
                      aria-checked={asCopy}
                      disabled={!!busy}
                      onClick={() => duplicate(!asCopy)}
                    >
                      <Tick on={asCopy} />
                      另存副本
                    </button>
                  )}
                  {copying ? (
                    <>
                      <p className="hint">
                        将笔记正文、收藏和画面说明发送到配对的电脑，后续同步会关联到新副本。不会发送原视频和图片。超过
                        1 MB 时可取消附加内容。
                      </p>
                      {!!n.segments?.length && (
                        <button
                          className="check-option"
                          role="checkbox"
                          aria-checked={transcript}
                          disabled={!!busy}
                          onClick={() => original(!transcript)}
                        >
                          <Tick on={transcript} />
                          附带原文
                        </button>
                      )}
                      <button
                        className="check-option"
                        role="checkbox"
                        aria-checked={personal}
                        disabled={!!busy}
                        onClick={() => privateFields(!personal)}
                      >
                        <Tick on={personal} />
                        附带个人笔记和追问记录
                      </button>
                    </>
                  ) : (
                    <p className="hint">
                      更新电脑笔记的标题、收藏和个人笔记。两端的原文与追问记录保持独立。电脑上的版本已有更新时会停止同步。
                    </p>
                  )}
                  <p className="hint">请先在电脑「设置 → 手机」中为本机开启 AI。</p>
                </>
              )}
            </div>
          ) : tab === '删除' ? (
            <p className="hint">这会永久删除手机上的笔记、画面副本和追问记录。原视频和已导出的文件将保留。</p>
          ) : (
            <div className="stack">
              <Choice
                label="导出格式"
                value={format}
                change={exportAs}
                labels={
                  n.timing !== 'none' && n.segments?.length
                    ? { md: 'Markdown', txt: '纯文本', srt: 'SRT 字幕' }
                    : { md: 'Markdown', txt: '纯文本' }
                }
              />
              <p className="hint">
                {format === 'srt'
                  ? '仅保存带时间的字幕到 Movies/LiteSave。'
                  : '将保存完整笔记，包含原文、个人笔记和追问记录。文件在 Download/LiteSave 中，其他获得相应权限的应用可能读取。'}
              </p>
            </div>
          )}
        </div>
      )}
    </Sheet>
  )
}
