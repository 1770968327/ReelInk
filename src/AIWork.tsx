import { useState } from 'react'
import { call, chooseMaterials, chooseSubtitle } from './api'
import { basename, date, duration, message, states, type Task } from './model'
import {
  asFile,
  asTask,
  describe,
  mergeSources,
  localSpeech,
  sourceKey,
  styles,
  pending,
  type AIProps,
  type Enqueued,
  type Material,
  type Options,
  type Job,
} from './ai'
import { Checkbox, Dialog, GlyphButton, Icon, SiteMark, Thumb } from './control'
import { NoteOptions } from './AISettings'

import { EmptyArt } from './Workspace'
import { Badge } from './components/ui/badge'

export function Confirm({
  title,
  body,
  label,
  accept,
  close,
}: {
  title: string
  body: string
  label: string
  accept: () => void
  close: () => void
}) {
  return (
    <Dialog title={title} close={close}>
      <p className="dialog-desc">{body}</p>
      <div className="dialog-foot">
        <button className="btn btn--secondary" onClick={close}>
          取消
        </button>
        <button className="btn btn--primary" onClick={accept}>
          {label}
        </button>
      </div>
    </Dialog>
  )
}

function Recent({
  tasks,
  close,
  add,
  sources,
}: {
  tasks: Task[]
  close: () => void
  add: (rows: Material[]) => void
  sources: Material[]
}) {
  const [query, setQuery] = useState('')
  const [selected, pick] = useState<string[]>([])
  const ready = tasks.filter(
    (t) => t.status === 'completed' && t.format !== 'cover' && !sources.some((s) => s.taskId === t.id),
  )
  const shown = ready.filter((t) => t.title.toLowerCase().includes(query.trim().toLowerCase()))
  return (
    <Dialog title="选择已完成的任务" close={close} large>
      <label className="search-box ai-filter">
        <Icon name="search" size={17} />
        <input
          type="search"
          aria-label="搜索已下载内容"
          placeholder="搜索视频、音频或字幕"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      <div className="settings-scroll recent-media">
        {shown.map((t) => (
          <Checkbox
            key={t.id}
            checked={selected.includes(t.id)}
            set={(add) => pick(add ? [...selected, t.id] : selected.filter((i) => i !== t.id))}
          >
            <Thumb clip={t} format={t.format} />
            <span>
              <strong>{t.title}</strong>
              <small>
                {t.format.toUpperCase()} · {date(t.createdAt)}
              </small>
            </span>
          </Checkbox>
        ))}
        {!shown.length && (
          <p className="dialog-desc">
            {ready.length ? '没有符合条件的内容。' : '暂时没有更多已完成的任务，也可以选择本机文件。'}
          </p>
        )}
      </div>
      <div className="dialog-foot">
        <button className="btn btn--secondary" onClick={close}>
          取消
        </button>
        <button
          className="btn btn--primary"
          disabled={!selected.length}
          onClick={() => {
            add(ready.filter((t) => selected.includes(t.id)).map(asTask))
            close()
          }}
        >
          添加所选{selected.length ? '（' + selected.length + '）' : ''}
        </button>
      </div>
    </Dialog>
  )
}

function Queue({ ai, refresh, toast, openNote, library, settings }: AIProps & { library: () => void }) {
  const [remove, setRemove] = useState<Job>()
  const [retry, setRetry] = useState<Job>()
  const [localRetry, setLocalRetry] = useState<Job>()
  const canRetryLocal = (job: Job) =>
    ai.localSpeechAvailable &&
    job.status === 'failed' &&
    !job.localSpeech &&
    (job.mode === 'auto' || job.mode === 'speech') &&
    (job.failedAt?.startsWith('在线转写') ||
      job.error.includes('未配置语音识别') ||
      (!job.failedAt && job.error.includes('找不到 AI 模型或接口')))
  const run = async (job: Job, op: string) => {
    setRemove(undefined)
    setRetry(undefined)
    setLocalRetry(undefined)
    try {
      await call('ai.action', { id: job.id, op })
      await refresh()
    } catch (e) {
      toast(message(e))
    }
  }
  const todo = ai.jobs
    .filter(pending)
    .reverse()
    .sort((a, b) => Number(b.status === 'running') - Number(a.status === 'running'))
  const rest = ai.jobs.filter((j) => !pending(j) && j.status !== 'completed')
  const done = ai.jobs.filter((j) => j.status === 'completed').slice(0, 4)
  const items = [...todo, ...rest, ...done]
  return (
    <aside className="analysis-queue">
      <div className="ai-row">
        <h2 className="flex items-center gap-2">
          <Icon name="list" size={17} />
          总结任务{todo.length > 0 && <span className="count">{todo.length}</span>}
        </h2>
        <button className="text-button" onClick={library}>
          打开知识库 <Icon name="arrow-up-right" size={16} />
        </button>
      </div>
      {!items.length ? (
        <div className="analysis-empty">
          <EmptyArt />
          <h3>还没有总结任务</h3>
          <p>
            生成的笔记会保存在本机知识库，
            <br />
            可按章节回看视频、搜索原文或继续提问。
          </p>
          {!ai.profiles.length && (
            <button className="text-button blue-link" onClick={settings}>
              连接 AI 服务 <Icon name="arrow-right" size={16} />
            </button>
          )}
        </div>
      ) : (
        <div className="flex-scroll jobs">
          {items.map((j) => (
            <article className="job" key={j.id} data-status={j.status}>
              <div className="ai-row">
                <div className="job-name">
                  {j.status === 'completed' ? (
                    <button className="note-link" title={j.title} onClick={() => openNote(j.id)}>
                      {j.title}
                    </button>
                  ) : (
                    <strong title={j.title}>{j.title}</strong>
                  )}
                  <p>
                    <SiteMark site={j.platform} label={false} />
                    {styles[j.style]}
                    <span>·</span>
                    {j.status === 'completed'
                      ? duration(j.duration) || '已生成'
                      : j.status === 'waiting' || j.status === 'running'
                        ? j.stage
                        : states[j.status]}
                  </p>
                </div>
                {pending(j) ? (
                  <GlyphButton icon="square" title="停止总结" onClick={() => run(j, 'cancel')} />
                ) : j.status === 'completed' ? (
                  <button className="text-button blue-link" onClick={() => openNote(j.id)}>
                    阅读笔记
                    <Icon name="chevron-right" size={15} />
                  </button>
                ) : (
                  <div className="inline">
                    <GlyphButton icon="rotate-cw" title="重新总结" onClick={() => setRetry(j)} />
                    <GlyphButton icon="x" title="移除总结任务" onClick={() => setRemove(j)} />
                  </div>
                )}
              </div>
              {j.status === 'running' && (
                <div className="progress-line">
                  <progress value={j.progress} max={100} aria-label="总结进度" />
                  <span>{j.progress}%</span>
                </div>
              )}
              {j.error && (
                <p className="error-line" role="alert">
                  {j.error}
                </p>
              )}
              {canRetryLocal(j) && (
                <button className="text-button blue-link local-retry" onClick={() => setLocalRetry(j)}>
                  <Icon name="audio-lines" size={15} /> 改用本机转写
                </button>
              )}
              {j.status === 'completed' && <p className="job-summary">{j.snippet}</p>}
            </article>
          ))}
        </div>
      )}
      {remove && (
        <Confirm
          title="移除总结任务？"
          body="只会移除这条任务，原始素材和下载记录会保留。"
          close={() => setRemove(undefined)}
          accept={() => run(remove, 'remove')}
          label="移除"
        />
      )}
      {retry && (
        <Confirm
          title="重新生成总结？"
          body={'将从头分析“' + retry.sourceTitle + '”。使用当前服务设置，已经完成的请求可能会再次计费。'}
          close={() => setRetry(undefined)}
          accept={() => run(retry, 'retry')}
          label="继续总结"
        />
      )}
      {localRetry && (
        <Confirm
          title="用本机语音转写重试？"
          body={
            '本次用 Whisper 识别“' +
            localRetry.sourceTitle +
            '”。音频留在电脑上。转写文字' +
            (localRetry.vision ? '和关键画面' : '') +
            '会发送给已选服务，可能计费。其他任务的设置保持不变。'
          }
          close={() => setLocalRetry(undefined)}
          accept={() => run(localRetry, 'retryLocal')}
          label="转写并总结"
        />
      )}
    </aside>
  )
}

type WorkProps = AIProps & {
  tasks: Task[]
  sources: Material[]
  setSources: (items: Material[]) => void
  options: Options
  change: (options: Partial<Options>) => void
  link: () => void
  library: () => void
}
export function AIWork(props: WorkProps) {
  const { ai, toast, tasks, sources, setSources, link, options, change, refresh, settings, openNote } = props
  const [busy, setBusy] = useState(false)
  const [choosing, show] = useState(false)
  const [duplicate, setDuplicate] = useState<Job>()
  const [warning, fail] = useState('')
  const pref = ai.settings
  const configured = ai.profiles.some((p) => p.id === options.profile)
  const speechLabel = !['auto', 'speech'].includes(options.mode)
    ? ''
    : pref.speechProfile === localSpeech
      ? ai.localSpeechAvailable
        ? '本机转写'
        : '本机转写不可用'
      : pref.speechProfile
        ? '在线转写'
        : '未启用转写'
  const needsVoice = options.mode === 'speech' && !pref.speechProfile
  const needsVision = (options.mode === 'visual' || options.vision) && !pref.visionProfile
  const missing = !configured || needsVoice || needsVision
  function add(rows: Material[]) {
    const all = mergeSources(sources, rows)
    if (all.length > 200) return toast('一次最多选择 200 项')
    setSources(all)
    fail('')
  }
  async function files() {
    try {
      add((await chooseMaterials()).map(asFile))
    } catch (e) {
      toast(message(e))
    }
  }
  async function attach(s: Material) {
    try {
      const subtitle = s.subtitle ? '' : await chooseSubtitle()
      if (subtitle !== null) setSources(sources.map((row) => (row === s ? { ...row, subtitle } : row)))
    } catch (e) {
      toast(message(e))
    }
  }
  const submit = async (force = false) => {
    if (busy) return
    if (missing) return settings()
    if (!sources.length) return files()
    fail('')
    setBusy(true)
    setDuplicate(undefined)
    try {
      const result = await call<Enqueued>('ai.start', {
        sources: sources.map(({ taskId, path, subtitle }) => ({ taskId, path, subtitle })),
        options,
        force,
      })
      await refresh()
      if (!result.added.length && result.duplicates.length === 1) {
        const previous = ai.jobs.find((j) => j.id === result.duplicates[0])
        if (previous?.status === 'completed') {
          setDuplicate(previous)
          return
        }
      }
      toast(
        (result.added.length ? '已添加 ' + result.added.length + ' 个总结任务' : '') +
          (result.duplicates.length
            ? (result.added.length ? '，' : '') + '已跳过 ' + result.duplicates.length + ' 个重复任务'
            : ''),
      )
      setSources([])
    } catch (e) {
      fail(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="ai-view wrap pane-in">
      <div className="history-top">
        <h1>AI 总结</h1>
        <div className="inline">
          {configured && (
            <div className="model-status">
              {speechLabel && (
                <Badge variant="secondary">
                  <Icon name="audio-lines" size={14} />
                  {speechLabel}
                </Badge>
              )}
              <span>{ai.profiles.find((p) => p.id === options.profile)?.model || 'CLI 默认模型'}</span>
            </div>
          )}
          <button className="text-button" onClick={settings}>
            <Icon name="sliders-horizontal" size={17} />
            AI 设置
          </button>
        </div>
      </div>
      <div className="work-columns">
        <div className="analysis-form">
          <div className="ai-row">
            <h2 className="flex items-center gap-2">
              <Icon name="clapperboard" size={17} />
              视频素材{sources.length > 0 && <span className="count">{sources.length}</span>}
            </h2>
            {!!sources.length && (
              <button
                className="text-button"
                onClick={() => {
                  setSources([])
                  fail('')
                }}
              >
                清空
              </button>
            )}
          </div>
          {!sources.length ? (
            <button className="media-drop" onClick={files}>
              <Icon name="file-up" size={27} />
              <strong>拖入素材，或选择本机文件</strong>
              <span>可多选视频、音频、字幕或 TXT</span>
            </button>
          ) : (
            <div className="materials">
              {sources.map((s) => (
                <div key={sourceKey(s)} className="ai-row">
                  <Icon name={s.taskId ? 'download' : 'clapperboard'} size={17} />
                  <span title={s.path || s.title}>
                    {s.title}
                    {s.subtitle && <small>{basename(s.subtitle)}</small>}
                  </span>
                  {['auto', 'subtitle'].includes(options.mode) &&
                    !(s.path
                      ? /\.(srt|vtt|ass|ssa|txt)$/i.test(s.path)
                      : tasks.some((t) => t.id === s.taskId && t.format === 'srt')) && (
                      <GlyphButton
                        title={s.subtitle ? '移除外挂字幕' : '添加外挂字幕'}
                        icon={s.subtitle ? 'captions-off' : 'captions'}
                        onClick={() => attach(s)}
                      />
                    )}
                  <GlyphButton
                    title="移除素材"
                    icon="x"
                    onClick={() => setSources(sources.filter((v) => v !== s))}
                  />
                </div>
              ))}
            </div>
          )}
          <div className="source-actions">
            {sources.length > 0 && (
              <button className="text-button" onClick={files}>
                <Icon name="plus" size={16} />
                添加文件
              </button>
            )}
            <button className="text-button" onClick={() => show(true)}>
              <Icon name="history" size={16} />
              从历史选择
            </button>
            <button className="text-button" onClick={link}>
              <Icon name="link" size={16} />
              粘贴视频链接
            </button>
          </div>
          <NoteOptions
            options={options}
            update={(patch) => {
              fail('')
              change(patch)
            }}
            profiles={ai.profiles}
          />
          <div className="ai-row">
            <Checkbox
              checked={options.mode === 'visual' || options.vision}
              disabled={options.mode === 'visual'}
              set={(vision) => change({ vision })}
            >
              分析关键画面
            </Checkbox>
          </div>
          {warning ? (
            <p className="error-line" role="alert">
              {warning}
            </p>
          ) : (
            <p className="ai-help">
              {!configured
                ? '连接 OpenAI 兼容接口、第三方中转或本机 Codex CLI 后即可开始。'
                : needsVoice
                  ? '请在“模型分配”中设置语音转写服务。'
                  : needsVision
                    ? '请在“模型分配”中设置画面识别服务。'
                    : '会将' +
                      describe(options, pref) +
                      '发送到所选服务，可能计费。' +
                      (options.mode === 'auto' && !pref.speechProfile && !options.vision
                        ? '无字幕时需配置语音转写。'
                        : '')}
            </p>
          )}
          <button className="btn btn--primary wide" onClick={() => submit()} disabled={busy}>
            <Icon name={missing ? 'plug' : 'notebook-pen'} size={19} />
            {busy
              ? '正在添加…'
              : missing
                ? '设置 AI 服务'
                : sources.length
                  ? '生成总结' + (sources.length > 1 ? '（' + sources.length + '）' : '')
                  : '选择素材'}
          </button>
        </div>
        <Queue {...props} />
      </div>
      {choosing && <Recent tasks={tasks} sources={sources} close={() => show(false)} add={add} />}
      {duplicate && (
        <Dialog title="已有相同的笔记" close={() => setDuplicate(undefined)}>
          <p className="dialog-desc">
            已用相同的素材和模型生成过“{duplicate.title}”。重新生成会保留之前的笔记，可能再次计费。
          </p>
          <div className="dialog-foot">
            <button className="btn btn--secondary" onClick={() => submit(true)}>
              重新生成
            </button>
            <button className="btn btn--primary" onClick={() => openNote(duplicate.id)}>
              打开已有笔记
            </button>
          </div>
        </Dialog>
      )}
    </section>
  )
}
