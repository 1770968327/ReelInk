import { useEffect, useRef, useState } from 'react'
import { ArrowRight, BookOpen, ChevronRight, Link2, Plus, Search } from 'lucide-react'
import { motion } from 'motion/react'
import { Dialog, Thumb } from './control'
import { formats, names, states, type Task } from './model'
import { styles, type Job } from './ai'

export type Destination = 'library' | 'history'
export type ResultsProps = {
  tasks: Task[]
  jobs: Job[]
  openTask: (task: Task) => void
  openNote: (id: string) => void
  focusLink: () => void
}
type Result = Job | Task

function latest(a: Result, b: Result) {
  return b.updatedAt - a.updatedAt || b.createdAt - a.createdAt
}

function ResultButton({ item, source, choose }: { item: Result; source?: Task; choose: () => void }) {
  const note = 'taskId' in item
  const clip = note ? source : item
  const title = item.title || (note ? item.sourceTitle : item.url.split('?')[0])
  const caption = note
    ? 'AI 笔记 · ' + styles[item.style]
    : names[item.platform] +
      ' · ' +
      (item.actualQuality ? item.actualQuality + 'p ' : '') +
      formats[item.format] +
      (item.status === 'completed' ? '' : ' · ' + states[item.status])
  return (
    <button className="quick-result" onClick={choose} title={title}>
      {clip ? (
        <Thumb clip={clip} format={clip.format} />
      ) : (
        <span className="thumb">
          <BookOpen size={19} />
        </span>
      )}
      <span>
        <strong>{title}</strong>
        <small>{caption}</small>
      </span>
      <ChevronRight size={15} aria-hidden />
    </button>
  )
}

export function QuickView({
  target,
  anchor,
  data,
  close,
  finish,
  navigate,
}: {
  target: Destination
  anchor: HTMLButtonElement
  data: ResultsProps
  close: () => void
  finish: () => void
  navigate: (target: Destination | 'summary') => void
}) {
  const ref = useRef<HTMLElement>(null)
  const library = target === 'library'
  const rows = library
    ? data.jobs.filter((job) => job.status === 'completed')
    : data.tasks.filter((task) => task.status === 'completed' && task.platform !== 'local')
  const rect = anchor.getBoundingClientRect()
  const left = (anchor.closest('aside')?.getBoundingClientRect().right ?? rect.right) + 12
  const top = Math.max(8, Math.min(rect.top - 6, window.innerHeight - 386))
  useEffect(() => {
    const outside = (e: Event) => {
      const node = e.target as Node
      if (!ref.current?.contains(node) && !anchor.contains(node)) close()
    }
    const reposition = () => close()
    const parent = anchor.closest('.side-panel')
    ref.current?.querySelector<HTMLButtonElement>('.quick-result,.quick-more')?.focus({ preventScroll: true })
    document.addEventListener('pointerdown', outside)
    document.addEventListener('focusin', outside)
    window.addEventListener('resize', reposition)
    parent?.addEventListener('scroll', reposition)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('focusin', outside)
      window.removeEventListener('resize', reposition)
      parent?.removeEventListener('scroll', reposition)
    }
  }, [anchor, close])
  const title = library ? '最近 AI 笔记' : '最近下载'
  return (
    <motion.section
      ref={ref}
      role="dialog"
      aria-label={title}
      id={'quick-' + target}
      className="quick-view"
      style={{ left, top }}
      initial={{ opacity: 0, x: -8, scale: 0.96 }}
      animate={{ opacity: 1, x: 0, scale: 1 }}
      exit={{ opacity: 0, x: -8, scale: 0.96, transition: { duration: 0.14 } }}
      transition={{ type: 'spring', stiffness: 380, damping: 32 }}
    >
      <div className="quick-heading">
        {title}
        <small>{rows.length}</small>
        <button
          aria-label={library ? '新建 AI 总结' : '新建下载'}
          onClick={() => {
            finish()
            if (library) navigate('summary')
            else data.focusLink()
          }}
        >
          <Plus size={16} />
        </button>
      </div>
      {rows
        .sort(latest)
        .slice(0, 4)
        .map((item) => (
          <ResultButton
            key={item.id}
            item={item}
            source={'taskId' in item ? data.tasks.find((t) => t.id === item.taskId) : undefined}
            choose={() => {
              finish()
              if ('taskId' in item) data.openNote(item.id)
              else data.openTask(item)
            }}
          />
        ))}
      {!rows.length && <p className="quick-empty">{library ? '还没有已完成的笔记' : '还没有已完成的下载'}</p>}
      <button
        className="quick-more"
        onClick={() => {
          finish()
          navigate(target)
        }}
      >
        查看全部{library ? '笔记' : '记录'}
        <ArrowRight size={15} />
      </button>
    </motion.section>
  )
}

export function WorkspaceSearch({ data, close }: { data: ResultsProps; close: () => void }) {
  const [term, setTerm] = useState('')
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    input.current?.focus()
  }, [])
  const query = term.trim().toLowerCase()
  const tasks = new Map(data.tasks.map((task) => [task.id, task]))
  const rows = [...data.tasks, ...data.jobs.filter((job) => job.status === 'completed')]
    .filter(
      (row) =>
        !query ||
        [
          row.title,
          names[row.platform],
          ...('taskId' in row
            ? [row.sourceTitle, row.snippet, ...row.tags]
            : [row.author, row.url, row.path]),
        ].some((s) => s?.toLowerCase().includes(query)),
    )
    .sort(latest)
  function select(row?: Result) {
    close()
    if (!row) data.focusLink()
    else if ('taskId' in row) data.openNote(row.id)
    else data.openTask(row)
  }
  return (
    <Dialog title="搜索任务与笔记" close={close}>
      <label className="search-box command-input">
        <Search size={17} />
        <input
          type="search"
          ref={input}
          aria-label="搜索任务与笔记"
          placeholder="输入标题、作者、链接或笔记关键词"
          value={term}
          onChange={(e) => setTerm(e.target.value)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'l') {
              e.preventDefault()
              select()
              return
            }
            if (e.key === 'Enter' && !e.nativeEvent.isComposing && (!query || rows.length)) {
              e.preventDefault()
              select(query ? rows[0] : undefined)
            }
          }}
        />
      </label>
      <div className="quick-list flex-scroll">
        {!query && (
          <button className="locate-link" onClick={() => select()}>
            <Link2 size={17} />
            定位视频链接<kbd>Ctrl L</kbd>
          </button>
        )}
        {rows.slice(0, 50).map((row) => (
          <ResultButton
            key={('taskId' in row ? 'note-' : 'task-') + row.id}
            item={row}
            source={'taskId' in row ? tasks.get(row.taskId) : undefined}
            choose={() => select(row)}
          />
        ))}
        {query && !rows.length && <p className="quick-empty">没有匹配的任务或笔记</p>}
        {rows.length > 50 && <p className="quick-empty">显示最近 50 项，请输入更具体的关键词</p>}
      </div>
    </Dialog>
  )
}
