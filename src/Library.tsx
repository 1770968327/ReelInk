import { useEffect, useRef, useState } from 'react'
import { call } from './api'
import { date, duration, message } from './model'
import { modelChoices, styles, type AIProps, type Chat, type Citation, type Job, type Reply } from './ai'
import { Checkbox, Dialog, GlyphButton, Icon, Select, SiteMark } from './control'
import { EmptyArt } from './Workspace'
import { LayoutGrid, Rows3 } from 'lucide-react'

export function Discussion({
  ai,
  toast,
  settings,
  notes,
  initial = [],
  onChat,
  jump,
}: Pick<AIProps, 'ai' | 'toast' | 'settings'> & {
  notes: Job[]
  initial?: Chat[]
  onChat?: (chat: Chat[]) => void
  jump: (citation: Citation) => void
}) {
  const [chat, setChat] = useState(initial)
  const [question, type] = useState('')
  const [profile, setProfile] = useState(ai.settings.profile)
  const [busy, setBusy] = useState(false)
  const [error, fail] = useState('')
  const running = useRef('')
  const area = useRef<HTMLDivElement>(null)
  const multiple = notes.length > 1
  const chosen = ai.profiles.find((p) => p.id === profile)?.id || ai.settings.profile
  const stop = () => {
    const key = running.current
    if (key) {
      running.current = ''
      void call('ai.stopAsk', { key }).catch(() => {})
    }
  }
  useEffect(() => () => stop(), [])
  useEffect(() => {
    if (area.current) area.current.scrollTop = area.current.scrollHeight
  }, [chat, busy])
  const ask = async () => {
    if (!question.trim() || running.current) return
    const key = 'q' + Date.now().toString(36)
    running.current = key
    setBusy(true)
    fail('')
    try {
      const reply = await call<Reply>('ai.ask', {
        ids: notes.map((n) => n.id),
        question,
        profile: chosen,
        key,
      })
      if (key !== running.current) return
      const messages: Chat[] = [
        ...chat.slice(-98),
        { role: 'user', content: question },
        { role: 'assistant', content: reply.answer, citations: reply.citations },
      ]
      setChat(messages)
      onChat?.(messages)
      type('')
    } catch (e) {
      if (key === running.current) fail(message(e))
    } finally {
      if (key === running.current) {
        running.current = ''
        setBusy(false)
      }
    }
  }
  const clear = async () => {
    if (!multiple) {
      try {
        await call('ai.edit', { id: notes[0].id, clearChat: true })
      } catch (e) {
        toast(message(e))
        return
      }
    }
    setChat([])
    onChat?.([])
    fail('')
  }
  return (
    <div className="discussion">
      <div className="ai-row">
        <Select
          label="问答服务"
          compact
          disabled={busy || !ai.profiles.length}
          value={chosen}
          options={ai.profiles.length ? modelChoices(ai) : [{ label: '未连接服务', value: '' }]}
          change={setProfile}
        />
        {chat.length > 0 && <GlyphButton title="清空对话" icon="eraser" disabled={busy} onClick={clear} />}
      </div>
      <div className="flex-scroll thread" ref={area} aria-live="polite">
        {!chat.length && !busy && (
          <div className="ask-empty">
            <Icon name="messages-square" size={26} />
            <h3>{multiple ? '对比所选的 ' + notes.length + ' 篇笔记' : '向视频提问'}</h3>
            <p>
              {multiple ? '每次提问独立检索，退出后不保存对话。' : '回答优先引用原文片段，对话保存在本机。'}
            </p>
            <button
              className="text-button blue-link"
              onClick={() =>
                type(
                  multiple
                    ? '这些视频有哪些一致的结论和不同的观点？'
                    : '作者最重要的观点是什么？请列出依据。',
                )
              }
            >
              {multiple ? '对比各篇观点' : '提炼核心观点'}
              <Icon name="corner-up-left" size={15} />
            </button>
          </div>
        )}
        {chat.map((m, i) => (
          <div key={i} className={'bubble ' + m.role}>
            <strong>{m.role === 'user' ? '你' : 'AI 回答'}</strong>
            <p>{m.content}</p>
            {!!m.citations?.length && (
              <div className="citations">
                {m.citations.map((c, n) => (
                  <button
                    type="button"
                    key={n}
                    onClick={() => jump(c)}
                    title={notes.find((j) => j.id === c.id)?.title}
                  >
                    <Icon name="quote" size={13} />
                    {multiple ? '笔记 ' + (notes.findIndex((j) => j.id === c.id) + 1) + ' · ' : ''}
                    {duration(c.start) || '查看来源'}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
        {busy && (
          <>
            <div className="bubble user">
              <strong>你</strong>
              <p>{question}</p>
            </div>
            <p className="ai-help">
              <Icon className="spin" name="loader-circle" size={16} /> 正在整理回答…
            </p>
          </>
        )}
      </div>
      {error && (
        <p className="error-line" role="alert">
          {error}
        </p>
      )}
      <div className="ask-input">
        <textarea
          aria-label="输入问题"
          maxLength={4000}
          rows={2}
          value={question}
          disabled={busy}
          placeholder={multiple ? '结合这些笔记提问…' : '输入问题，可带时间码…'}
          onChange={(e) => type(e.target.value)}
          onKeyDown={(e) => {
            if (e.ctrlKey && e.key === 'Enter' && chosen && !e.nativeEvent.isComposing) void ask()
          }}
        />
        <div className="ai-row">
          <small>仅发送问题和相关片段{multiple ? '' : '及近期对话'}</small>
          {busy ? (
            <button
              className="text-button"
              onClick={() => {
                stop()
                setBusy(false)
              }}
            >
              停止回答
            </button>
          ) : !chosen ? (
            <button className="text-button blue-link" onClick={settings}>
              设置服务
            </button>
          ) : (
            <button className="text-button blue-link" onClick={ask} disabled={!question.trim()}>
              <Icon name="send" size={16} />
              发送
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

export function Favorite({ job, refresh, toast }: { job: Job } & Pick<AIProps, 'refresh' | 'toast'>) {
  const change = async () => {
    try {
      await call('ai.edit', { id: job.id, favorite: !job.favorite })
      await refresh()
    } catch (e) {
      toast(message(e))
    }
  }
  return (
    <GlyphButton
      title={job.favorite ? '取消收藏' : '收藏笔记'}
      icon="bookmark"
      className={job.favorite ? 'saved' : ''}
      onClick={change}
    />
  )
}

export function Library(props: AIProps & { create: () => void }) {
  const { ai, openNote, create } = props
  const [query, search] = useState('')
  const [match, setMatch] = useState<string[]>()
  const [tag, filter] = useState('')
  const [favorites, toggle] = useState(false)
  const [selecting, select] = useState(false)
  const [list, pick] = useState<string[]>([])
  const [asking, ask] = useState(false)
  const [visible, limit] = useState(60)
  const [tiles, setTiles] = useState(() => {
    try {
      return localStorage.getItem('reelink.library') === 'grid'
    } catch {
      return false
    }
  })
  const changeView = (useGrid: boolean) => {
    setTiles(useGrid)
    try {
      localStorage.setItem('reelink.library', useGrid ? 'grid' : 'rows')
    } catch {
      /* Locked webview */
    }
  }
  const entries = ai.jobs.filter((j) => j.status === 'completed')
  const terms = query.trim().toLowerCase()
  useEffect(() => {
    let live = true
    setMatch(undefined)
    limit(60)
    if (!terms) return
    const timer = window.setTimeout(() => {
      void call<string[]>('ai.search', { query: terms })
        .then((ids) => {
          if (live) setMatch(ids)
        })
        .catch((e) => {
          if (live) {
            setMatch([])
            props.toast(message(e))
          }
        })
    }, 180)
    return () => {
      live = false
      window.clearTimeout(timer)
    }
  }, [terms, entries.length, props.toast])
  const tags = [...new Set(entries.flatMap((j) => j.tags))].sort((a, b) => a.localeCompare(b, 'zh'))
  const results = entries.filter(
    (j) =>
      (!favorites || j.favorite) &&
      (!tag || j.tags.includes(tag)) &&
      (!terms ||
        match?.includes(j.id) ||
        [j.title, j.sourceTitle, j.snippet, ...j.tags].some((s) => s?.toLocaleLowerCase().includes(terms))),
  )
  const selection = entries.filter((j) => list.includes(j.id))
  const choose = (id: string, on: boolean) => pick((a) => (on ? [...a, id] : a.filter((i) => i !== id)))
  return (
    <section className="ai-view library wrap pane-in">
      <div className="history-top">
        <h1>
          知识库<span className="count">{entries.length}</span>
        </h1>
        <div className="inline">
          {entries.length > 1 && (
            <button
              className="text-button"
              onClick={() => {
                select(!selecting)
                pick([])
              }}
            >
              <Icon name={selecting ? 'x' : 'messages-square'} size={17} />
              {selecting ? '取消选择' : '跨笔记问答'}
            </button>
          )}
          {selecting ? (
            <button className="btn btn--primary" disabled={selection.length < 2} onClick={() => ask(true)}>
              提问（{selection.length}/8）
            </button>
          ) : (
            <button className="text-button blue-link" onClick={create}>
              <Icon name="plus" size={17} />
              新建总结
            </button>
          )}
        </div>
      </div>
      {entries.length > 0 ? (
        <>
          <div className="search-row">
            <label className="search-box">
              <Icon name="search" size={17} />
              <input
                type="search"
                aria-label="搜索笔记全文"
                maxLength={160}
                placeholder="搜索标题、摘要、标签、原文或个人笔记"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <Select
              label="按标签筛选"
              compact
              value={tag}
              options={[{ value: '', label: '全部标签' }, ...tags.map((value) => ({ value, label: value }))]}
              change={filter}
            />
            <button
              className={'text-button ' + (favorites ? 'blue-link saved' : '')}
              onClick={() => toggle(!favorites)}
              aria-pressed={favorites}
            >
              <Icon name="bookmark" size={16} />
              只看收藏
            </button>
            <div className="view-switch" role="group" aria-label="笔记布局">
              <button
                type="button"
                aria-pressed={!tiles}
                title="列表视图"
                aria-label="列表视图"
                onClick={() => changeView(false)}
              >
                <Rows3 aria-hidden="true" size={16} />
              </button>
              <button
                type="button"
                aria-pressed={tiles}
                title="网格视图"
                aria-label="网格视图"
                onClick={() => changeView(true)}
              >
                <LayoutGrid aria-hidden="true" size={16} />
              </button>
            </div>
          </div>
          {selecting && (
            <p className="ai-help">选择 2 至 8 篇笔记，可以跨视频对照观点或查找共同出现的内容。</p>
          )}
          <div className={'flex-scroll library-list' + (tiles ? ' tiles' : '')}>
            {results.slice(0, visible).map((j) => (
              <article key={j.id} className="ai-row note-row">
                {selecting && (
                  <Checkbox
                    checked={list.includes(j.id)}
                    disabled={list.length >= 8 && !list.includes(j.id)}
                    set={(on) => choose(j.id, on)}
                  >
                    <span className="visually-hidden">选择 {j.title}</span>
                  </Checkbox>
                )}
                <div className="note-body">
                  <button
                    className="note-link"
                    title={j.title}
                    onClick={() => (selecting ? choose(j.id, !list.includes(j.id)) : openNote(j.id))}
                    disabled={selecting && list.length >= 8 && !list.includes(j.id)}
                  >
                    {j.title}
                  </button>
                  <p className="job-summary">{j.snippet}</p>
                  <div className="note-byline">
                    <SiteMark site={j.platform} />
                    <span>{date(j.createdAt)}</span>
                    {j.duration > 0 && <span>{duration(j.duration)}</span>}
                    <span>{styles[j.style]}</span>
                    {j.tags.slice(0, 4).map((t) => (
                      <button type="button" key={t} onClick={() => filter(t)}>
                        #{t}
                      </button>
                    ))}
                  </div>
                </div>
                {!selecting && <Favorite job={j} {...props} />}
              </article>
            ))}
            {!results.length && (
              <div className="empty-history">
                <Icon name="search" size={24} />
                <p>{terms && !match ? '正在检索原文…' : '没有符合条件的笔记。'}</p>
                <button
                  className="text-button"
                  onClick={() => {
                    filter('')
                    toggle(false)
                    search('')
                  }}
                >
                  重置筛选
                </button>
              </div>
            )}
            {results.length > visible && (
              <button className="text-button blue-link" onClick={() => limit(visible + 60)}>
                显示更多
              </button>
            )}
          </div>
        </>
      ) : (
        <div className="analysis-empty library-blank">
          <EmptyArt />
          <h2>还没有视频笔记</h2>
          <p>从一段视频开始，完成后就能在这里查阅、导出和提问。</p>
          <button className="btn btn--primary" onClick={create}>
            去生成总结 <Icon name="arrow-right" size={17} />
          </button>
        </div>
      )}
      {asking && (
        <Dialog title="跨笔记问答" close={() => ask(false)} large>
          <details className="selected-notes">
            <summary>已选 {selection.length} 篇笔记</summary>
            {selection.map((j, i) => (
              <p key={j.id}>
                {i + 1}. {j.title}
              </p>
            ))}
          </details>
          <Discussion
            {...props}
            notes={selection}
            jump={(c) => {
              ask(false)
              openNote(c.id, c.start)
            }}
          />
        </Dialog>
      )}
    </section>
  )
}
