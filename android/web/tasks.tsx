import { useMemo, useState } from 'react'
import {
  ArrowRightLeft,
  BookOpen,
  Download,
  Sparkles,
  CheckCheck,
  CircleAlert,
  CircleCheck,
  Clock3,
  Ellipsis,
  FileSearch,
  History,
  ListVideo,
  Pause,
  Play,
  RefreshCcw,
  Search,
  Share2,
  Square,
  Trash2,
  X,
} from 'lucide-react'
import { date, duration, formats, names, size, states, type Operation } from '../../src/model'
import { active, complete, describeError, type Item } from './bridge'
import { Empty, IconButton, Platform, Row, Sheet, Tick } from './ui'

export const statusLabel = (t: Item) => (t.status === 'running' ? t.stage : states[t.status])
export type TaskHooks = {
  items: Item[]
  play?: (t: Item) => void
  act: (t: Item, op: Operation) => void
  open: (t: Item) => void
}
export function TaskRow({
  t,
  act,
  open,
  selected,
  toggle,
  play,
}: Omit<TaskHooks, 'items'> & {
  t: Item
  selected?: boolean
  toggle?: () => void
}) {
  const done = complete(t)
  const running = active(t)
  const valid = selected === undefined || !running
  const action = running
    ? t.kind === 'summary'
      ? 'cancel'
      : 'pause'
    : done
      ? 'view'
      : t.status === 'paused'
        ? 'resume'
        : 'retry'
  const labels = {
    cancel: '取消任务',
    pause: '暂停',
    view: t.remote ? '电脑成品' : t.noteId ? '阅读笔记' : '打开文件',
    resume: '继续',
    retry: '重试',
  }
  const pct = Math.floor(t.progress || 0)
  const time = t.duration ? duration(t.duration) : ''
  return (
    <div className={'task ' + t.status + (selected ? ' selected' : '')}>
      <div className="task-line">
        <button className="task-main grow" onClick={toggle || (() => open(t))} disabled={!valid}>
          {selected !== undefined ? (
            <Tick on={selected} />
          ) : (
            <div className="source-box">
              <Platform site={t.platform} />
            </div>
          )}
          <span className="grow">
            <b className="truncate">{t.title || names[t.platform]}</b>
            <small className="truncate">
              {t.author ? t.author + ' · ' : ''}
              {t.kind === 'summary'
                ? '总结'
                : t.kind === 'model'
                  ? '语音模型'
                  : t.kind === 'push'
                    ? '发送到电脑'
                    : t.kind === 'pull'
                      ? '接收到手机'
                      : t.format === 'cover'
                        ? '封面'
                        : t.format.toUpperCase()}
              {t.actualQuality ? ' ' + t.actualQuality + 'p' : ''}
              {time ? ' · ' + time : ''}
              {done && t.total ? ' · ' + size(t.total) : ''}
            </small>
          </span>
        </button>
        {selected === undefined && (
          <>
            {!(done && ['model', 'push'].includes(t.kind)) && (
              <IconButton
                label={labels[action]}
                icon={
                  action === 'view' && t.remote
                    ? Download
                    : action === 'view' && t.noteId
                      ? BookOpen
                      : action === 'cancel'
                        ? Square
                        : running
                          ? Pause
                          : action === 'retry'
                            ? RefreshCcw
                            : Play
                }
                onClick={() => (action === 'view' ? (play || open)(t) : act(t, action))}
                extra="task-action"
              />
            )}
            <IconButton label="任务详情" icon={Ellipsis} onClick={() => open(t)} />
          </>
        )}
      </div>
      <div className="task-meta">
        <span>
          {done ? <CircleCheck /> : t.status === 'failed' ? <CircleAlert /> : <Clock3 />}
          {statusLabel(t)}
        </span>
        <span>
          {t.status === 'running' ? (t.speed ? size(t.speed) + '/s · ' : '') + pct + '%' : date(t.createdAt)}
        </span>
      </div>
      {(running || t.status === 'paused') && (
        <div className="track">
          <i style={{ width: pct + '%' }} />
        </div>
      )}
      {t.error && <p className="err">{t.error}</p>}
    </div>
  )
}
export function Queue({
  history,
  items,
  act,
  open,
  pauseAll,
  play,
  kind = 'download',
}: TaskHooks & { kind?: 'download' | 'convert'; history: () => void; pauseAll: () => void }) {
  const visible = useMemo(
    () => [...items.filter(active), ...items.filter((t) => !active(t))].slice(0, 6),
    [items],
  )
  return (
    <section className="queue">
      <div className="section-heading">
        <h2>
          {kind === 'convert' ? '转换任务' : '下载队列'}
          {items.length > 0 && <em>{items.length}</em>}
        </h2>
        <div className="right-actions">
          {items.some(active) && (
            <button className="subtle" onClick={pauseAll}>
              全部暂停
            </button>
          )}
          <button className="subtle" onClick={history}>
            <History />
            历史记录
          </button>
        </div>
      </div>
      {visible.length ? (
        <div className="card">
          {visible.map((t) => (
            <TaskRow key={t.id} t={t} act={act} open={open} play={play} />
          ))}
        </div>
      ) : (
        <Empty
          icon={ListVideo}
          title={kind === 'convert' ? '还没有转换任务' : '还没有下载任务'}
          body={
            kind === 'convert' ? '选择文件后，可以在这里查看处理进度' : '粘贴链接，或从其他应用分享视频到影墨'
          }
        />
      )}
      {items.length > 6 && (
        <button className="more" onClick={history}>
          查看全部 {items.length} 条记录
        </button>
      )}
    </section>
  )
}
export function HistoryView({
  items,
  act,
  open,
  play,
  select,
  setSelect,
  remove,
  pc = false,
}: TaskHooks & {
  pc?: boolean
  select: string[] | null
  setSelect: (s: string[] | null) => void
  remove: (ids: string[]) => void
}) {
  const [term, search] = useState('')
  const [filter, change] = useState('全部')
  const [count, show] = useState(40)
  const visible = items.filter((t) => {
    const matches =
      filter === '全部' ||
      (filter === '已完成'
        ? complete(t)
        : filter === '未完成'
          ? active(t) || t.status === 'paused'
          : ['failed', 'cancelled'].includes(t.status))
    return (
      matches &&
      [t.title, t.url, t.author, names[t.platform]]
        .join(' ')
        .toLowerCase()
        .includes(term.trim().toLowerCase())
    )
  })
  const removable = visible.filter((t) => !active(t)).map((t) => t.id)
  const all = !!select && removable.length > 0 && removable.every((id) => select.includes(id))
  const reset = () => {
    if (select) setSelect([])
    show(40)
  }
  return (
    <section className="history-page">
      <div className="section-heading">
        <h1>
          {pc ? '电脑历史' : '历史记录'}
          <em>{items.length}</em>
        </h1>
        {!pc && (
          <button className="link" disabled={!items.length} onClick={() => setSelect(select ? null : [])}>
            {select ? '取消' : '批量删除'}
          </button>
        )}
      </div>
      <label className="search">
        <Search />
        <input
          value={term}
          type="search"
          placeholder="搜索标题、作者或链接"
          onChange={(e) => {
            search(e.target.value)
            reset()
          }}
        />
      </label>
      <div className="segmented">
        {['全部', '未完成', '已完成', '异常'].map((k) => (
          <button
            key={k}
            aria-pressed={filter === k}
            onClick={() => {
              change(k)
              reset()
            }}
          >
            {k}
          </button>
        ))}
      </div>
      {select && (
        <div className="selection">
          <button className="subtle" onClick={() => setSelect(all ? [] : removable)}>
            <Tick on={all} />
            {all ? '取消全选' : '全选可删除项'}
          </button>
          <button className="danger link" disabled={!select.length} onClick={() => remove(select)}>
            <Trash2 />
            删除 {select.length} 项
          </button>
        </div>
      )}
      {!visible.length ? (
        <Empty
          icon={FileSearch}
          title={items.length ? '未找到匹配记录' : '还没有历史记录'}
          body={items.length ? '试试其他关键词或筛选条件' : '下载和处理过的文件会显示在这里'}
        />
      ) : (
        <div className="card">
          {visible.slice(0, count).map((t) => (
            <TaskRow
              key={t.id}
              t={t}
              act={act}
              open={open}
              play={play}
              selected={select ? select.includes(t.id) : undefined}
              toggle={
                select
                  ? () =>
                      setSelect(
                        select.includes(t.id) ? select.filter((id) => id !== t.id) : [...select, t.id],
                      )
                  : undefined
              }
            />
          ))}
        </div>
      )}
      {visible.length > count && (
        <button className="more" onClick={() => show(count + 40)}>
          查看更多
        </button>
      )}
    </section>
  )
}
export function TaskDetails({
  item,
  close,
  remove,
  act,
  run,
  read,
  fromTask,
}: {
  read: (id: string) => void
  fromTask: (item: Item, to: 'ai' | 'convert') => void
  item: Item
  close: () => void
  remove: (ids: string[]) => void
  act: TaskHooks['act']
  run: (name: string, data: object) => void
}) {
  const files = item.files || []
  return (
    <Sheet title="任务详情" close={close}>
      <div className="details">
        <h3>{item.title}</h3>
        <p>
          <Platform site={item.platform} label /> ·{' '}
          {item.kind === 'push'
            ? '发送到电脑'
            : item.kind === 'pull'
              ? '接收到手机'
              : item.kind === 'model'
                ? 'Whisper'
                : item.kind === 'summary'
                  ? 'AI 总结'
                  : formats[item.format]}{' '}
          · {statusLabel(item)}
        </p>
        {item.warning && <p>{item.warning}</p>}
        {item.error && <p className="err">{item.error}</p>}
      </div>
      {files.map((f, index) => (
        <div className="file-row" key={index}>
          <button className="grow" onClick={() => run('view', { id: item.id, index })}>
            <Play />
            <span className="grow">
              <b className="truncate">{f.name}</b>
              <small>
                {f.location} · {size(f.size)}
              </small>
            </span>
          </button>
          <IconButton icon={Share2} label="分享文件" onClick={() => run('share', { id: item.id, index })} />
        </div>
      ))}
      {item.noteId && <Row icon={BookOpen} title="阅读笔记" onClick={() => read(item.noteId!)} />}
      {complete(item) && !!files.length && item.format !== 'cover' && (
        <>
          <Row icon={Sparkles} title="用 AI 总结" onClick={() => fromTask(item, 'ai')} />
          <Row icon={ArrowRightLeft} title="转换这个文件" onClick={() => fromTask(item, 'convert')} />
        </>
      )}
      {active(item) && item.kind !== 'summary' && (
        <Row icon={Pause} title="暂停" onClick={() => act(item, 'pause')} />
      )}
      {item.status === 'paused' && <Row icon={Play} title="继续任务" onClick={() => act(item, 'resume')} />}
      {(item.status === 'failed' || item.status === 'cancelled') && (
        <Row icon={RefreshCcw} title="重新尝试" onClick={() => act(item, 'retry')} />
      )}
      {(active(item) || item.status === 'paused') && (
        <Row icon={Square} danger title="取消任务" onClick={() => act(item, 'cancel')} />
      )}
      {!active(item) && <Row icon={Trash2} title="删除记录" danger onClick={() => remove([item.id])} />}
    </Sheet>
  )
}
export function RemoveSheet({
  ids,
  items,
  close,
  submit,
  toast,
}: {
  ids: string[]
  items: Item[]
  close: () => void
  submit: (files: boolean) => Promise<void>
  toast: (t: string) => void
}) {
  const [files, change] = useState(false)
  const [busy, wait] = useState(false)
  const n = items.filter((i) => ids.includes(i.id)).reduce((sum, t) => sum + (t.files?.length || 0), 0)
  async function confirm() {
    if (busy) return
    wait(true)
    try {
      await submit(files)
    } catch (e) {
      toast(describeError(e))
    } finally {
      wait(false)
    }
  }
  return (
    <Sheet
      title={'删除 ' + ids.length + ' 条记录？'}
      close={() => !busy && close()}
      foot={
        <div className="buttons">
          <button className="secondary" disabled={busy} onClick={close}>
            <X />
            取消
          </button>
          <button className="primary red" disabled={busy} onClick={confirm}>
            <Trash2 />
            {files ? '删除记录和文件' : '删除记录'}
          </button>
        </div>
      }
    >
      <p className="hint">
        {files ? '文件将直接从手机中删除，操作无法撤销。' : '删除记录后，已导出的文件仍会保留在手机中。'}
      </p>
      {n > 0 && (
        <button className="option" aria-pressed={files} onClick={() => change(!files)}>
          <span>
            <CheckCheck />
            同时删除 {n} 个本地文件
          </span>
          <Tick on={files} />
        </button>
      )}
    </Sheet>
  )
}
