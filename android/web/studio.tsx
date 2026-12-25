import { useState } from 'react'
import {
  ArrowRightLeft,
  BookOpen,
  Captions,
  ClipboardPaste,
  FileInput,
  FileText,
  FileVideo,
  History,
  Link2,
  LoaderCircle,
  SlidersHorizontal,
  Sparkles,
  X,
} from 'lucide-react'
import { languages, modes, styles } from '../../src/ai'
import { formats, size } from '../../src/model'
import { active, call, complete, describeError, type Item } from './bridge'
import { Choice, CheckOption, type Doc, type Profile } from './aiSettings'
import { Empty, IconButton, Row, Sheet } from './ui'
import { TaskRow, type TaskHooks } from './tasks'

export type JobInput = {
  docs: Doc[]
  kind: 'file' | 'link' | 'text'
  text: string
  link: string
  caption?: Doc
  mode: string
  language: string
  style: string
  vision: boolean
  format: string
}
export const initialJob: JobInput = {
  docs: [],
  kind: 'file',
  text: '',
  link: '',
  mode: 'auto',
  language: 'zh-Hans',
  style: 'notes',
  vision: false,
  format: 'mp4',
}
export const isText = (d: Doc) => /\.(txt|ass|ssa|srt|vtt)$/i.test(d.name)
export const taskDoc = (t: Item): Doc => ({
  taskId: t.id,
  name: t.files?.[0]?.name || t.title,
  size: t.total,
})
const same = (a: Doc, b: Doc) => (a.ref || a.taskId) === (b.ref || b.taskId)
type Action = (s: string) => void
type Props = {
  ai?: boolean
  profile: Profile
  ready: boolean
  draft: JobInput
  update: (d: JobInput) => void
  items: Item[]
  toast: Action
  refresh: () => Promise<void>
  settings: () => void
}
export function Studio({
  ai = false,
  profile,
  ready,
  draft: d,
  update,
  items,
  toast,
  refresh,
  settings,
}: Props) {
  const [old, history] = useState(false)
  const [loading, wait] = useState('')
  const [error, fail] = useState('')
  const patch = (data: Partial<JobInput>) => {
    update({ ...d, ...data })
    fail('')
  }
  const files = d.kind === 'file' || !ai
  const plain = ai && (d.kind === 'text' || (files && d.docs.length > 0 && d.docs.every(isText)))
  const wantsSubs = !plain && ['auto', 'subtitle'].includes(d.mode)
  const hasCaption = wantsSubs && files && d.docs.length === 1 && d.caption
  const have = files ? d.docs.length > 0 : !!(d.kind === 'text' ? d.text : d.link).trim()
  const choices = items.filter((t) => complete(t) && t.files?.length && t.format !== 'cover')
  const append = (docs: Doc[]) => {
    const all = [...d.docs]
    for (const doc of docs) if (!all.some((v) => same(doc, v))) all.push(doc)
    if (all.length > 20) throw new Error('每批最多 20 项，请分批处理。')
    patch({
      docs: all,
      caption: all.length === 1 ? d.caption : undefined,
      format: all.length > 0 && all.every(isText) ? 'srt' : d.format,
    })
  }
  async function run(action: string) {
    if (loading) return
    wait(action)
    fail('')
    try {
      if (action === 'pick' || action === 'pick.caption') {
        const picked = await call<Doc[] | null>(action)
        if (picked?.length) {
          if (action === 'pick') append(picked)
          else if (!isText(picked[0])) throw new Error('请选择字幕文件或 TXT。')
          else patch({ caption: picked[0] })
        }
      } else if (action === 'paste') {
        const value = await call<string>('paste', { longText: d.kind === 'text' })
        if (value) patch({ [d.kind]: value })
        else fail('剪贴板中没有可用的文字。')
      } else {
        if (ai && !profile.model) {
          settings()
          return
        }
        if (!have) {
          fail(files ? '请先选择要处理的文件。' : '请先输入内容。')
          return
        }
        const options = {
          mode: plain ? 'subtitle' : d.mode,
          style: d.style,
          language: d.language,
          vision: !plain && d.mode !== 'visual' && d.vision,
        }
        const data = files
          ? { sources: d.docs }
          : d.kind === 'link'
            ? { sources: (await call<string[]>('links', { text: d.link })).map((link) => ({ link })) }
            : { text: d.text }
        const r = await call<{ added: string[] }>('create', {
          kind: ai ? 'summary' : 'convert',
          ...data,
          caption: hasCaption || undefined,
          options,
          format: d.format,
        })
        patch(files ? { docs: [], caption: undefined } : { [d.kind]: '' })
        toast('已添加 ' + r.added.length + ' 个' + (ai ? '总结' : '转换') + '任务')
        await refresh()
      }
    } catch (e) {
      fail(describeError(e))
    } finally {
      wait('')
    }
  }
  const disclosures: string[] = []
  if (plain || wantsSubs) disclosures.push('文字')
  if (!plain && !hasCaption && ['auto', 'speech'].includes(d.mode) && profile.speech !== 'off') {
    disclosures.push(
      (d.mode === 'auto' ? '无字幕时的' : '') + (profile.speech === 'local' ? '本机转写文本' : '音频'),
    )
  }
  if (!plain && (d.vision || d.mode === 'visual')) disclosures.push('抽样画面')
  const first = ai ? 'AI 总结' : '格式转换'
  return (
    <section className="studio">
      <div className="section-heading">
        <h1>{first}</h1>
        {ai && (
          <button className="link" onClick={settings}>
            <SlidersHorizontal />
            AI 设置
          </button>
        )}
      </div>
      <div className="card studio-card">
        {ai && (
          <div className="segmented">
            {(
              [
                ['file', '本机素材'],
                ['link', '视频链接'],
                ['text', '粘贴文字'],
              ] as const
            ).map(([v, k]) => (
              <button
                key={v}
                disabled={!!loading}
                aria-pressed={d.kind === v}
                onClick={() => patch({ kind: v })}
              >
                {k}
              </button>
            ))}
          </div>
        )}
        {files ? (
          <div className="choose-source">
            {d.docs.length === 0 ? (
              <button className="pick" disabled={!!loading} onClick={() => run('pick')}>
                <span>
                  <FileInput />
                </span>
                <b>选择本机文件</b>
                <small>视频、音频、字幕{ai ? '或 TXT' : ''} · 支持多选</small>
              </button>
            ) : (
              <div className="chosen-files">
                {d.docs.map((doc, i) => (
                  <div className="doc-row" key={doc.ref || doc.taskId}>
                    {isText(doc) ? <FileText /> : <FileVideo />}
                    <span className="grow truncate">
                      {doc.name}
                      {doc.size > 0 && <small>{size(doc.size)}</small>}
                    </span>
                    <IconButton
                      label={'移除素材 ' + (i + 1)}
                      icon={X}
                      onClick={() => patch({ docs: d.docs.filter((v) => !same(doc, v)), caption: undefined })}
                    />
                  </div>
                ))}
              </div>
            )}
            <div className="tools">
              <button className="link" disabled={!!loading} onClick={() => history(true)}>
                <History />
                从历史选择
              </button>
              {d.docs.length > 0 && (
                <button className="link" disabled={!!loading} onClick={() => run('pick')}>
                  <FileInput />
                  继续添加
                </button>
              )}
            </div>
          </div>
        ) : (
          <>
            <div className="paste">
              <div className="textbox">
                {d.kind === 'text' ? <FileText /> : <Link2 />}
                <textarea
                  rows={5}
                  maxLength={d.kind === 'text' ? 120000 : 32000}
                  placeholder={
                    d.kind === 'text'
                      ? '粘贴讲稿、字幕正文或会议记录'
                      : '粘贴视频链接或分享文案，多个链接可换行'
                  }
                  value={d.kind === 'text' ? d.text : d.link}
                  disabled={!!loading}
                  onChange={(e) => patch({ [d.kind]: e.target.value })}
                />
              </div>
              <div className="paste-foot">
                <button className="link" disabled={!!loading} onClick={() => run('paste')}>
                  <ClipboardPaste />
                  粘贴
                </button>
                <button className="subtle" disabled={!!loading} onClick={() => patch({ [d.kind]: '' })}>
                  清空
                </button>
              </div>
            </div>
            {d.kind === 'link' && (
              <p className="hint">临时下载单条视频并尝试获取字幕。完成后清理临时文件，最多 20 条。</p>
            )}
          </>
        )}
        {ai ? (
          <div className="settings-set">
            <div className="duo">
              <Choice label="笔记类型" value={d.style} labels={styles} change={(style) => patch({ style })} />
              <Choice
                label="输出语言"
                value={d.language}
                labels={languages}
                change={(language) => patch({ language })}
              />
            </div>
            {!plain && (
              <>
                <div className="duo">
                  <Choice label="分析方式" value={d.mode} labels={modes} change={(mode) => patch({ mode })} />
                  {d.mode !== 'visual' && (
                    <CheckOption
                      label="分析画面"
                      checked={d.vision}
                      toggle={() => patch({ vision: !d.vision })}
                    />
                  )}
                </div>
                {wantsSubs &&
                  files &&
                  d.docs.length === 1 &&
                  (d.caption ? (
                    <div className="doc-row">
                      <Captions />
                      <span className="truncate grow">{d.caption.name}</span>
                      <IconButton label="移除字幕" icon={X} onClick={() => patch({ caption: undefined })} />
                    </div>
                  ) : (
                    <button className="link attach" disabled={!!loading} onClick={() => run('pick.caption')}>
                      <Captions />
                      附加字幕
                    </button>
                  ))}
              </>
            )}
            {profile.model && (
              <button className="summary-service" onClick={settings}>
                <span className="grow truncate">{profile.model}</span>
                {profile.model && (
                  <small>
                    {profile.speech === 'local'
                      ? '本机转写'
                      : profile.speech === 'off'
                        ? '未开转写'
                        : '在线转写'}
                  </small>
                )}
              </button>
            )}
            <p className="hint">
              {profile.model
                ? '将向已选服务发送' + disclosures.join('、') + '，可能计费。'
                : '支持 OpenAI 兼容的中转和本机接口。'}
            </p>
            {!plain &&
              !hasCaption &&
              ['auto', 'speech'].includes(d.mode) &&
              profile.speech === 'local' &&
              !ready && <p className="hint">尚未安装本机语音模型，无字幕素材需先在 AI 设置中下载或导入。</p>}
          </div>
        ) : (
          <>
            <Choice label="转换为" value={d.format} labels={formats} change={(format) => patch({ format })} />
            <p className="hint">在手机上处理，另存到系统媒体库。原文件会保留。</p>
          </>
        )}
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
        <button className="primary" disabled={!!loading} onClick={() => run('start')}>
          {loading ? <LoaderCircle className="spin" /> : ai ? <Sparkles /> : <ArrowRightLeft />}
          {loading === 'start' ? '正在提交' : ai ? (profile.model ? '开始总结' : '配置 AI 服务') : '开始转换'}
        </button>
      </div>
      {old && (
        <Sheet title="从历史选择" close={() => history(false)}>
          {!choices.length ? (
            <Empty icon={History} title="没有可用的成品" body="已完成的视频、音频和字幕会显示在这里" />
          ) : (
            choices.map((t) => (
              <Row
                key={t.id}
                icon={FileVideo}
                title={t.title}
                body={formats[t.format] + ' · ' + size(t.total)}
                onClick={() => {
                  try {
                    append([taskDoc(t)])
                    history(false)
                  } catch (e) {
                    toast(describeError(e))
                  }
                }}
              />
            ))
          )}
        </Sheet>
      )}
    </section>
  )
}

export function AnalysisQueue({
  items,
  act,
  open,
  read,
  library,
}: TaskHooks & { read: Action; library: () => void }) {
  const [count, more] = useState(6)
  const tasks = items.filter((t) => t.kind === 'summary' || t.kind === 'model')
  const rows = [...tasks.filter(active), ...tasks.filter((t) => !active(t))]
  const pick = (t: Item) => (t.noteId ? read(t.noteId) : open(t))
  return (
    <section className="queue">
      <div className="section-heading">
        <h2>总结任务{rows.length > 0 && <em>{rows.length}</em>}</h2>
        <button className="subtle" onClick={library}>
          <BookOpen />
          知识库
        </button>
      </div>
      {rows.length ? (
        <div className="card">
          {rows.slice(0, count).map((t) => (
            <TaskRow key={t.id} t={t} act={act} open={open} play={pick} />
          ))}
        </div>
      ) : (
        <Empty icon={Sparkles} title="还没有总结任务" body="生成的笔记可在知识库离线阅读" />
      )}
      {rows.length > count && (
        <button className="more" onClick={() => more(count + 20)}>
          查看更多
        </button>
      )}
    </section>
  )
}
