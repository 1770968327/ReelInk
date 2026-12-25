import { useEffect, useRef, useState } from 'react'
import { Checkbox as SelectionBox } from './components/ui/checkbox'
import { Checkbox, Dialog, Icon } from './control'
import { message, terminal, type Task } from './model'
import { call } from './api'
import type { Ops } from './Tasks'

type Selection = { ids: Set<string>; toggle: (id: string) => void }
type Removal = { tasks: Task[]; mode: 'single' | 'batch' | 'clear' }
type Result = { removed: number; files: number; failed: number; missing: number; reason: string }

export function RemoveDialog({
  removal: { tasks, mode },
  ops,
  close,
  done,
}: {
  removal: Removal
  ops: Ops
  close: () => void
  done: () => void
}) {
  const [deleteFiles, setFiles] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const pending = useRef(false)
  const count = tasks.length
  const outputs = tasks.filter(
    (t) => t.platform !== 'saved' && t.status === 'completed' && (t.path || t.extras?.length),
  )
  const recovered = tasks.some((t) => t.platform === 'saved')
  const total = outputs.reduce((n, t) => n + Number(Boolean(t.path)) + (t.extras?.length ?? 0), 0)
  const title =
    mode === 'clear'
      ? '清空全部历史记录？'
      : mode === 'single'
        ? '移除这条记录？'
        : `删除选中的 ${count} 条记录？`
  const action = mode === 'clear' ? '清空历史' : mode === 'single' ? '移除记录' : '确认删除'
  async function submit() {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setProblem('')
    try {
      const result = await call<Result>('removeTasks', { ids: tasks.map((t) => t.id), deleteFiles })
      await ops.refresh()
      if (result.failed) {
        if (!result.removed) {
          setProblem(`${result.reason}已保留记录，可取消勾选后只删除记录。`)
          return
        }
        ops.toast(`已删除 ${result.removed} 条，保留 ${result.failed} 条。${result.reason}`)
      } else if (deleteFiles) {
        ops.toast(
          `已删除 ${result.removed} 条记录，已处理 ${result.files} 个文件${result.missing ? '，另有 ' + result.missing + ' 个已不存在' : ''}`,
        )
      } else {
        ops.toast(`已删除 ${result.removed} 条记录，本地文件已保留`)
      }
      done()
    } catch (error) {
      setProblem(message(error))
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  return (
    <Dialog
      title={title}
      close={() => {
        if (!pending.current) close()
      }}
    >
      <p className="dialog-desc">
        {mode === 'single' ? (
          <span className="removal-title">{tasks[0].title}</span>
        ) : mode === 'clear' ? (
          `将删除所有来源的 ${count} 条历史记录，包括筛选外的记录。`
        ) : (
          '这些记录将同时从队列和历史记录中移除。'
        )}
        记录删除后无法恢复，AI 笔记会保留。
      </p>
      <div className={'removal-option' + (deleteFiles ? ' with-files' : '')}>
        <Checkbox checked={deleteFiles} disabled={busy || !total} set={setFiles}>
          同时删除本地文件
        </Checkbox>
        <p>
          {recovered && '找回的文件只移除记录，原文件始终保留。'}
          {!total && recovered
            ? null
            : !total
              ? '这些记录没有已导出的文件。'
              : deleteFiles
                ? `将把关联的 ${total} 个文件移入回收站，含已保存的封面和字幕。转换原文件会保留，笔记中的原视频可能无法播放。`
                : '默认只删除记录，保留下载、转换结果、封面和字幕。'}
        </p>
      </div>
      {problem && (
        <p role="alert" className="error-line">
          {problem}
        </p>
      )}
      <div className="dialog-foot">
        <button type="button" className="btn btn--secondary" disabled={busy} onClick={close}>
          取消
        </button>
        <button type="button" className="btn remove-confirm" disabled={busy} onClick={submit}>
          {busy ? '正在删除…' : deleteFiles ? '删除记录和文件' : action}
        </button>
      </div>
    </Dialog>
  )
}

export function RowCheck({ task, selection }: { task: Task; selection: Selection }) {
  const canSelect = terminal(task.status)
  return (
    <SelectionBox
      className="row-check"
      aria-label={`选择 ${task.title}`}
      title={canSelect ? '选择这条记录' : '任务结束或取消后可选择'}
      checked={canSelect && selection.ids.has(task.id)}
      disabled={!canSelect}
      onCheckedChange={() => selection.toggle(task.id)}
    />
  )
}
export type TaskSelection = Selection

// Select against the complete filtered set, including rows below “显示更多”.
// Freeze the targets at confirmation so polling cannot add a newly finished task.
export function useTaskRemoval(rows: Task[], ops: Ops, scope: string) {
  const [ids, setIds] = useState<Set<string> | null>(null)
  const [removal, ask] = useState<Removal>()
  const eligible = rows.filter((t) => terminal(t.status))
  const chosen = eligible.filter((t) => ids?.has(t.id))
  const all = eligible.length > 0 && chosen.length === eligible.length
  useEffect(() => {
    setIds((current) => (current?.size ? new Set() : current))
  }, [scope])
  useEffect(() => {
    if (ids && chosen.length !== ids.size) {
      setIds((current) => (current === ids ? new Set(chosen.map((t) => t.id)) : current))
    }
  }, [ids, chosen])
  const toggle = (id: string) =>
    setIds((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  const cancel = () => setIds(null)
  const selection = ids ? { ids, toggle } : undefined
  return {
    selection,
    button: (
      <button
        type="button"
        className="text-button enter-removal"
        title="批量删除"
        aria-label="批量删除"
        disabled={!eligible.length}
        onClick={() => setIds(new Set())}
      >
        <Icon name="list-checks" size={16} />
        <span>批量删除</span>
      </button>
    ),
    toolbar: (
      <div className="removal-bar" role="group" aria-label="批量删除记录">
        <label className="check">
          <SelectionBox
            aria-label="全选当前筛选结果"
            checked={all || (chosen.length ? 'indeterminate' : false)}
            disabled={!eligible.length}
            onCheckedChange={() => setIds(new Set(all ? [] : eligible.map((t) => t.id)))}
          />
          <span>全选</span>
        </label>
        <span className="removal-count" aria-live="polite">
          已选 {chosen.length} / {eligible.length}
        </span>
        <button type="button" className="text-button" onClick={cancel}>
          取消
        </button>
        <button
          type="button"
          className="btn btn--sm remove-selected"
          disabled={!chosen.length}
          onClick={() => ask({ tasks: chosen, mode: 'batch' })}
        >
          <Icon name="trash-2" size={15} />
          删除
        </button>
      </div>
    ),
    clear: (tasks: Task[]) => ask({ tasks, mode: 'clear' }),
    dialog: removal && (
      <RemoveDialog
        removal={removal}
        ops={ops}
        close={() => ask(undefined)}
        done={() => {
          ask(undefined)
          cancel()
        }}
      />
    ),
  }
}
