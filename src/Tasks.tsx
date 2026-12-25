import { useEffect, useState } from 'react'
import { call, chooseFolder, copyText } from './api'
import { FolderSearch } from 'lucide-react'
import {
  active,
  basename,
  date,
  displayUrl,
  duration,
  formats,
  matchTasks,
  message,
  names,
  qualityLabels,
  sites,
  size,
  states,
  terminal,
} from './model'
import type { Operation, Task, Status, Site } from './model'
import { Dialog, GlyphButton, Icon, Select, SiteMark, Thumb } from './control'
import { useIndicator } from './transitions'
import { EmptyArt } from './Workspace'
import { RemoveDialog, RowCheck, useTaskRemoval, type TaskSelection } from './TaskRemoval'

export type Ops = {
  perform: (id: string, op: Operation) => Promise<void>
  open: (mode: 'directory' | 'reveal' | 'file', id?: string) => void
  toast: (message: string) => void
  refresh: () => Promise<void>
  show: (t: Task) => void
  summarize: (t: Task) => void
  hasNote: (id: string) => boolean
}

function TaskButtons({
  task,
  ops,
  remove,
  missing = false,
}: {
  task: Task
  ops: Ops
  remove?: () => void
  missing?: boolean
}) {
  const { status, id } = task
  const action = (op: Operation) => () => void ops.perform(id, op)
  return (
    <div className="task-actions">
      {active(status) && <GlyphButton icon="pause" title="暂停任务" onClick={action('pause')} />}
      {status === 'paused' && <GlyphButton icon="play" title="继续任务" onClick={action('resume')} />}
      {status === 'completed' && task.format !== 'cover' && (ops.hasNote(id) || !missing) && (
        <GlyphButton
          icon={ops.hasNote(id) ? 'book-open' : 'notebook-pen'}
          title={ops.hasNote(id) ? '查看 AI 笔记' : 'AI 总结视频'}
          onClick={() => ops.summarize(task)}
        />
      )}
      {!terminal(status) && <GlyphButton icon="square" title="取消任务" onClick={action('cancel')} />}
      {(status === 'failed' || status === 'cancelled') && (
        <GlyphButton icon="rotate-cw" title="重试任务" onClick={action('retry')} />
      )}
      {status === 'completed' && !missing && (
        <>
          <GlyphButton icon="folder-open" title="在文件夹中显示" onClick={() => ops.open('reveal', id)} />
          <GlyphButton
            icon={['mp4', 'mp3'].includes(task.format) ? 'play' : 'external-link'}
            title="打开文件"
            onClick={() => ops.open('file', id)}
          />
        </>
      )}
      {remove && terminal(status) && <GlyphButton icon="trash-2" title="移除记录" onClick={remove} />}
      {!remove && <GlyphButton icon="ellipsis" title="任务详情" onClick={() => ops.show(task)} />}
    </div>
  )
}

function Columns({ local = false }: { local?: boolean }) {
  return (
    <div className="task-heading row-grid" aria-hidden="true">
      <span>{local ? '文件名称' : '标题 / 来源'}</span>
      <span className="file-kind">格式</span>
      <span className="file-size">大小</span>
      <span className="file-state">状态</span>
      <span>操作</span>
    </div>
  )
}

function TaskRow({
  task: t,
  ops,
  history,
  selection,
}: {
  task: Task
  ops: Ops
  history?: boolean
  selection?: TaskSelection
}) {
  const running = active(t.status) || t.status === 'paused'
  const statusText = t.status === 'running' ? t.stage || '准备中' : states[t.status]
  const quality =
    t.format === 'mp4' && t.platform !== 'local' && t.platform !== 'saved'
      ? t.actualQuality
        ? t.actualQuality + 'p'
        : (qualityLabels[t.quality] ?? t.quality + 'p')
      : ''
  const code = formats[t.format].split(' ')[0]
  const bytes = t.total > 0 ? size(t.total) : '—'
  return (
    <article
      className={
        'task-row ' +
        t.status +
        (selection ? ' selecting' : '') +
        (selection?.ids.has(t.id) ? ' is-selected' : '')
      }
    >
      {selection && <RowCheck task={t} selection={selection} />}
      <div className="task-main row-grid">
        <button
          className="task-left"
          title={t.title}
          disabled={!!selection && !terminal(t.status)}
          onClick={() => (selection ? selection.toggle(t.id) : ops.show(t))}
        >
          <Thumb clip={t} format={t.format} />
          <span className="clip-meta">
            <span className="clip-title">{t.title}</span>
            <span className="clip-sub">
              <SiteMark site={t.platform} />
              {t.author && <span className="author">{t.author}</span>}
              {history && <span className="task-date">{date(t.createdAt)}</span>}
              <span className="mobile-format">
                {code} {quality && <small>{quality}</small>}
              </span>
              <span className="mobile-size">{bytes}</span>
            </span>
          </span>
        </button>
        <div className="file-kind">
          <span>{code}</span>
          {quality && <small>{quality}</small>}
        </div>
        <span className="file-size">{bytes}</span>
        <span className={'status file-state ' + t.status} title={statusText}>
          <Icon
            size={14}
            className={t.status === 'running' ? 'spin' : ''}
            name={
              (
                {
                  completed: 'circle-check',
                  failed: 'circle-alert',
                  paused: 'circle-pause',
                  running: 'loader-circle',
                  queued: 'clock-3',
                  cancelled: 'circle-x',
                } as const
              )[t.status]
            }
          />
          <span>{running && t.status === 'running' ? Math.floor(t.progress) + '%' : statusText}</span>
        </span>
        {selection && terminal(t.status) ? (
          <span className="select-status">{selection.ids.has(t.id) ? '已选择' : '可选择'}</span>
        ) : (
          <TaskButtons task={t} ops={ops} />
        )}
      </div>
      {running && t.status !== 'queued' && (
        <div className="progress-line">
          <div
            className="progress"
            role="progressbar"
            aria-label={'进度 ' + t.title}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(t.progress)}
          >
            <i style={{ transform: 'scaleX(' + Math.min(1, t.progress / 100) + ')' }} />
          </div>
          <div className="transfer">
            <span>{t.status === 'running' ? statusText : Math.floor(t.progress) + '%'}</span>
            {t.total > 0 && (
              <span>
                {size(t.downloaded)} / {size(t.total)}
              </span>
            )}
            {t.speed > 0 && <span className="speed">{size(t.speed)}/s</span>}
            {!!t.eta && t.eta > 0 && <span>还需 {duration(t.eta)}</span>}
          </div>
        </div>
      )}
      {(t.error || t.warning) && <p className={t.error ? 'error-line' : 'notice'}>{t.error || t.warning}</p>}
    </article>
  )
}

type Sample = { seconds: number; image: string }

function FilmCheck({ task, back, close }: { task: Task; back: () => void; close: () => void }) {
  const [frames, setFrames] = useState<Sample[]>([])
  const [problem, setProblem] = useState('')
  const [index, pick] = useState(0)
  useEffect(() => {
    let valid = true
    void call<Sample[]>('frames', { id: task.id })
      .then((list) => {
        if (valid) setFrames(list)
      })
      .catch((err) => {
        if (valid) setProblem(message(err))
      })
    return () => {
      valid = false
    }
  }, [task.id])
  return (
    <Dialog title="抽查视频画面" close={close} large>
      <div className="film-check">
        {problem ? (
          <p className="error-line" role="alert">
            {problem}
          </p>
        ) : frames.length ? (
          <>
            <img
              width={1280}
              height={720}
              src={frames[index].image}
              alt={'视频画面 ' + duration(frames[index].seconds)}
            />
            <div className="sample-controls" role="group" aria-label="选择抽查时间">
              {frames.map((frame, i) => (
                <button
                  key={i}
                  className="text-button"
                  type="button"
                  aria-pressed={index === i}
                  onClick={() => pick(i)}
                >
                  {duration(frame.seconds)}
                </button>
              ))}
            </div>
          </>
        ) : (
          <div role="status" className="sample-loading">
            <Icon name="loader-circle" className="spin" />
            正在从本机视频提取画面…
          </div>
        )}
      </div>
      <p className="notice">可在这些画面中查看水印和署名。抽查不能覆盖整段视频，原文件会保留。</p>
      <div className="dialog-foot">
        <button type="button" className="text-button" onClick={back}>
          <Icon name="arrow-left" size={16} />
          返回详情
        </button>
      </div>
    </Dialog>
  )
}

export function TaskDetails({ task: t, ops, close }: { task: Task; ops: Ops; close: () => void }) {
  const local = t.platform === 'local'
  const recovered = t.platform === 'saved'
  const [missing, setMissing] = useState(false)
  const [sampling, sample] = useState(false)
  const [removing, confirm] = useState(false)
  useEffect(() => {
    let live = true
    const check = () => {
      if (t.status === 'completed')
        void call<boolean>('exists', { id: t.id })
          .then((found) => {
            if (live) setMissing(!found)
          })
          .catch(() => {})
      else setMissing(false)
    }
    check()
    window.addEventListener('focus', check)
    return () => {
      live = false
      window.removeEventListener('focus', check)
    }
  }, [t.id, t.status, t.path])
  if (sampling) return <FilmCheck task={t} back={() => sample(false)} close={close} />
  if (removing)
    return (
      <RemoveDialog
        removal={{ mode: 'single', tasks: [t] }}
        ops={ops}
        close={() => confirm(false)}
        done={close}
      />
    )
  return (
    <Dialog title="任务详情" close={close}>
      <div className="detail-main">
        <Thumb clip={t} format={t.format} />
        <div>
          <h3>{t.title}</h3>
          <span className="clip-sub">
            <SiteMark site={t.platform} />
            <span>{states[t.status]}</span>
          </span>
        </div>
      </div>
      <dl className="details">
        {!recovered && (
          <>
            <dt>{local ? '来源文件' : '视频链接'}</dt>
            <dd>
              {t.platform === 'web' ? displayUrl(t.url) : t.url}
              <GlyphButton
                icon="copy"
                size={15}
                title="复制来源"
                onClick={() =>
                  void copyText(t.url)
                    .then(() => ops.toast('已复制来源'))
                    .catch(() => ops.toast('无法访问剪贴板'))
                }
              />
            </dd>
          </>
        )}
        {t.author && (
          <>
            <dt>{local ? '源格式' : '作者'}</dt>
            <dd>{t.author}</dd>
          </>
        )}
        <dt>保存格式</dt>
        <dd>
          {formats[t.format]} {t.resolution ?? ''}
        </dd>
        {t.duration > 0 && (
          <>
            <dt>时长</dt>
            <dd>{duration(t.duration)}</dd>
          </>
        )}
        <dt>创建时间</dt>
        <dd>{date(t.createdAt)}</dd>
        <dt>{t.path ? '文件位置' : '保存位置'}</dt>
        <dd>{t.path || t.directory}</dd>
        {t.extras?.length ? (
          <>
            <dt>附加文件</dt>
            <dd>
              {t.extras.map((p) => (
                <div key={p} title={p}>
                  {basename(p)}
                </div>
              ))}
            </dd>
          </>
        ) : null}
        {!local && !recovered && t.format === 'mp4' && (
          <>
            <dt>水印状态</dt>
            <dd>{t.watermark === 'unmarked' ? '来源标注无水印' : '来源未确认'}，保留画面中已有的标识。</dd>
          </>
        )}
      </dl>
      {(t.error || t.warning) && <p className={t.error ? 'error-line' : 'notice'}>{t.error || t.warning}</p>}
      {missing && (
        <p className="error-line" role="alert">
          {recovered
            ? '文件已移动或删除，请在历史记录中重新选择文件所在目录。'
            : '文件可能已被移动或删除，可以重新' + (local ? '转换' : '下载') + '。'}
        </p>
      )}
      <div className="dialog-foot">
        {missing && !recovered && (
          <button type="button" className="text-button" onClick={() => void ops.perform(t.id, 'retry')}>
            重新{local ? '转换' : '下载'}
          </button>
        )}
        {!missing && t.status === 'completed' && t.format === 'mp4' && (
          <button type="button" className="text-button sample-link" onClick={() => sample(true)}>
            <Icon name="eye" size={17} />
            抽查画面
          </button>
        )}
        <TaskButtons task={t} ops={ops} remove={() => confirm(true)} missing={missing} />
      </div>
    </Dialog>
  )
}

const filters = [
  ['all', '全部'],
  ['ongoing', '未完成'],
  ['completed', '已完成'],
  ['failed', '异常'],
] as const
export type QueueFilter = (typeof filters)[number][0]
function RecoverDownloads({ ops, reset }: { ops: Ops; reset?: () => void }) {
  const [busy, setBusy] = useState(false)
  async function recover() {
    setBusy(true)
    try {
      const folder = await chooseFolder('选择旧版 LiteSave 或下载文件夹，找回其中的 MP4 和 MP3')
      if (!folder) return
      const { added, skipped } = await call<{ added: number; skipped: number }>('recoverDownloads', {
        folder,
      })
      await ops.refresh()
      if (added || skipped) reset?.()
      ops.toast(
        added
          ? `已找回 ${added} 个文件，跳过 ${skipped} 个重复项。原文件保留在原目录。`
          : skipped
            ? '这些文件已在队列中。'
            : '所选目录没有可找回的 MP4 或 MP3 文件。',
      )
    } catch (e) {
      ops.toast(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <button
      className="text-button recover-downloads"
      disabled={busy}
      onClick={recover}
      title="选择旧版目录，将已有的 MP4、MP3 加入队列，原文件位置不变"
    >
      <FolderSearch size={16} />
      {busy ? '正在查找…' : '找回下载'}
    </button>
  )
}
export function Board({
  tasks,
  ops,
  toHistory,
  local,
  filter,
  setFilter,
}: {
  tasks: Task[]
  ops: Ops
  toHistory: () => void
  local: boolean
  filter: QueueFilter
  setFilter: (filter: QueueFilter) => void
}) {
  const activeItems = tasks.filter((t) => !terminal(t.status))
  const marker = useIndicator(filter)
  const [limit, setLimit] = useState(50)
  const filtered =
    filter === 'all'
      ? [...activeItems, ...tasks.filter((t) => terminal(t.status))]
      : filter === 'ongoing'
        ? activeItems
        : tasks.filter((t) => t.status === filter || (filter === 'failed' && t.status === 'cancelled'))
  const visible = filtered.slice(0, limit)
  const batch = useTaskRemoval(filtered, ops, filter)
  const pausable = activeItems.filter((t) => active(t.status))
  const [changing, change] = useState(false)
  async function group() {
    change(true)
    try {
      await call('group', { local, op: pausable.length ? 'pause' : 'resume' })
      await ops.refresh()
    } catch (err) {
      ops.toast(message(err))
    } finally {
      change(false)
    }
  }
  return (
    <div className="queue-pane">
      <div className="board-head">
        <div className="flex items-center min-w-0 gap-2">
          <h2>{local ? '转换队列' : '下载队列'}</h2>
          <output className="count" aria-label="队列任务数">
            {tasks.length}
          </output>
        </div>
        {batch.selection ? (
          batch.toolbar
        ) : (
          <>
            <div className="queue-filters" role="group" aria-label="筛选队列">
              {filters.map(([key, title]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={filter === key}
                  onClick={() => {
                    setFilter(key)
                    setLimit(50)
                  }}
                >
                  {filter === key && <span aria-hidden="true" ref={marker} className="filter-current" />}
                  <span>{title}</span>
                </button>
              ))}
            </div>
            <div className="inline queue-options">
              {activeItems.length > 1 && (
                <button
                  className="text-button"
                  disabled={changing}
                  onClick={group}
                  aria-label={pausable.length ? '全部暂停' : '全部继续'}
                  title={pausable.length ? '全部暂停' : '全部继续'}
                >
                  <Icon name={pausable.length ? 'pause' : 'play'} size={15} />
                  <span>{pausable.length ? '全部暂停' : '全部继续'}</span>
                </button>
              )}
              {tasks.length > 0 && batch.button}
              {tasks.length > 0 && (
                <button className="text-button" onClick={toHistory} aria-label="全部历史" title="全部历史">
                  <Icon name="history" size={15} />
                  <span>全部历史</span>
                </button>
              )}
            </div>
          </>
        )}
      </div>
      {batch.dialog}
      {visible.length ? (
        <>
          <Columns local={local} />
          <div key={filter} className="flex-scroll tasks pane-in">
            {visible.map((t) => (
              <TaskRow key={t.id} task={t} ops={ops} selection={batch.selection} />
            ))}
            {filtered.length > limit && (
              <button className="text-button show-more" onClick={() => setLimit((n) => n + 50)}>
                显示更多
              </button>
            )}
          </div>
        </>
      ) : (
        <div className="empty-queue">
          <EmptyArt />
          <h3>{filter !== 'all' ? '没有匹配的任务' : local ? '还没有转换任务' : '还没有下载任务'}</h3>
          {filter !== 'all' ? (
            <button className="text-button" onClick={() => setFilter('all')}>
              显示全部任务
            </button>
          ) : (
            <p>
              {local ? '选择本地文件后，在这里查看转换进度。' : '解析链接并开始下载后，任务会显示在这里。'}
            </p>
          )}
          {!local && filter === 'all' && <RecoverDownloads ops={ops} />}
        </div>
      )}
    </div>
  )
}

export function History({ tasks, ops }: { tasks: Task[]; ops: Ops }) {
  const [query, search] = useState('')
  const [platform, setPlatform] = useState<Site | 'all'>('all')
  const [filter, setFilter] = useState<Status | 'all'>('all')
  const records = tasks.filter((t) => terminal(t.status))
  const list = matchTasks(records, query, platform, filter)
  const batch = useTaskRemoval(list, ops, JSON.stringify([query, platform, filter]))
  return (
    <div className="history-view wrap pane-in">
      <div className="history-top">
        <h1>
          历史记录<span className="count">{records.length}</span>
        </h1>
        {batch.selection ? (
          batch.toolbar
        ) : (
          <div className="inline history-options">
            <RecoverDownloads
              ops={ops}
              reset={() => {
                search('')
                setPlatform('all')
                setFilter('all')
              }}
            />
            {batch.button}
            <button className="text-button" disabled={!records.length} onClick={() => batch.clear(records)}>
              <Icon name="trash-2" size={17} />
              清空历史
            </button>
          </div>
        )}
      </div>
      <div className="search-row">
        <label className="search-box">
          <Icon name="search" size={17} />
          <input
            type="search"
            value={query}
            onChange={(e) => search(e.target.value)}
            placeholder="搜索标题、作者或链接"
            aria-label="搜索历史记录"
          />
        </label>
        <Select<Site | 'all'>
          compact
          label="按来源筛选"
          value={platform}
          options={[
            { value: 'all', label: '全部来源' },
            ...[...sites, 'web' as const, 'local' as const, 'saved' as const].map((value) => ({
              value,
              label: names[value],
            })),
          ]}
          change={setPlatform}
        />
        <Select<Status | 'all'>
          compact
          label="按状态筛选"
          value={filter}
          options={[
            { value: 'all', label: '全部状态' },
            ...(['completed', 'failed', 'cancelled'] as const).map((value) => ({
              value,
              label: states[value],
            })),
          ]}
          change={setFilter}
        />
      </div>
      {!!list.length && <Columns />}
      <div className="flex-scroll history-list">
        {list.length ? (
          list.map((t) => <TaskRow key={t.id} task={t} ops={ops} selection={batch.selection} history />)
        ) : (
          <div className="empty-history">
            {records.length ? <Icon name="search" size={30} /> : <EmptyArt />}
            <h2>{records.length ? '没有匹配的任务' : '还没有历史记录'}</h2>
            <p>
              {records.length ? '换个关键词，或调整筛选条件。' : '已完成、失败和取消的任务会保存在这里。'}
            </p>
            {!!records.length && (
              <button
                className="text-button"
                onClick={() => {
                  search('')
                  setPlatform('all')
                  setFilter('all')
                }}
              >
                重置筛选
              </button>
            )}
          </div>
        )}
      </div>
      {batch.dialog}
    </div>
  )
}
