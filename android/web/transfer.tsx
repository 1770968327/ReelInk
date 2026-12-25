import { useState } from 'react'
import {
  ArrowUpFromLine,
  ArrowRightLeft,
  FileInput,
  FileVideo,
  FolderDown,
  History,
  Laptop,
  LoaderCircle,
  X,
} from 'lucide-react'
import { date, formats, size, type Format } from '../../src/model'
import { active, call, complete, describeError } from './bridge'
import { Choice, type Doc } from './aiSettings'
import { Empty, IconButton, Row, Sheet } from './ui'
import { TaskRow, type TaskHooks } from './tasks'
import { isText, taskDoc } from './studio'

export type Receipt = { id: string; name: string; size: number; createdAt: number }
type Props = { online: boolean; inbox: Receipt[]; toast: (t: string) => void; refresh: () => Promise<void> }
export function Transfers({
  online,
  items,
  open,
  act,
  play,
  inbox,
  toast,
  refresh,
  convert,
}: Props & TaskHooks & { convert: () => void }) {
  const [sheet, change] = useState<'' | 'files' | 'history'>('')
  const [selected, set] = useState<Doc[]>([])
  const [count, more] = useState(8)
  const [pending, working] = useState(false)
  const [err, fail] = useState('')
  const sources = items.filter((t) => complete(t) && t.files?.length && t.format !== 'cover')
  const records = items.filter((t) => ['push', 'pull'].includes(t.kind))
  const history = [...records.filter(active), ...records.filter((t) => !active(t))]
  const close = () => {
    change('')
    fail('')
    set([])
  }
  const confirm = (docs: Doc[]) => {
    set(docs)
    change('files')
  }
  async function pick() {
    try {
      const files = await call<Doc[] | null>('pick')
      if (files?.length) confirm(files)
    } catch (e) {
      toast(describeError(e))
    }
  }
  async function upload() {
    working(true)
    fail('')
    try {
      const r = await call<{ added: string[] }>('create', { kind: 'push', sources: selected })
      close()
      toast('已添加 ' + r.added.length + ' 个传输任务')
      await refresh()
    } catch (e) {
      fail(describeError(e))
    } finally {
      working(false)
    }
  }
  return (
    <section>
      <div className="section-heading">
        <h1>文件互传</h1>
      </div>
      <div className="card transfer-box">
        <button className="pick" onClick={pick} disabled={!online}>
          <span>
            <ArrowUpFromLine />
          </span>
          <b>发送到电脑</b>
          <small>视频、音频、字幕或 TXT · 可多选</small>
        </button>
        <div className="tools">
          <button className="link" disabled={!online} onClick={() => change('history')}>
            <History />
            从手机历史选择
          </button>
          <button className="link" onClick={convert}>
            <ArrowRightLeft />
            电脑转换
          </button>
        </div>
        <p className="hint">要接收电脑成品，请在「电脑历史」中打开已完成的任务，选择「保存到手机」。</p>
      </div>
      <div className="section-heading">
        <h2>传输记录{history.length > 0 && <em>{history.length}</em>}</h2>
        {online && <small>电脑已接收 {inbox.length} 项</small>}
      </div>
      {history.length ? (
        <div className="card">
          {history.slice(0, count).map((t) => (
            <TaskRow key={t.id} t={t} act={act} open={open} play={play} />
          ))}
        </div>
      ) : (
        <Empty icon={FolderDown} title="还没有传输记录" body="手机和电脑间的传输进度会显示在这里" />
      )}
      {count < history.length && (
        <button className="more" onClick={() => more(count + 24)}>
          查看更多
        </button>
      )}
      {sheet === 'history' && (
        <Sheet title="从手机历史选择" close={close}>
          {sources.length ? (
            sources.map((t) => (
              <Row
                key={t.id}
                icon={FileVideo}
                title={t.title}
                body={formats[t.format] + ' · ' + size(t.total)}
                onClick={() => confirm([taskDoc(t)])}
              />
            ))
          ) : (
            <Empty icon={History} title="手机还没有可用素材" body="已保存的音视频和字幕会显示在这里" />
          )}
        </Sheet>
      )}
      {sheet === 'files' && (
        <Sheet
          title={'将 ' + selected.length + ' 个文件发送到电脑'}
          close={() => !pending && close()}
          foot={
            <>
              {err && <p className="err">{err}</p>}
              <button className="primary" disabled={pending || !online || !selected.length} onClick={upload}>
                {pending ? <LoaderCircle className="spin" /> : <ArrowUpFromLine />}确认发送
              </button>
            </>
          }
        >
          <p className="hint">
            发送完整文件到当前配对电脑的「手机接收」目录。手机原文件会保留。请勿发送密钥、Cookie
            或其他敏感资料。
          </p>
          {selected.map((f) => (
            <div key={f.ref || f.taskId} className="doc-row">
              <FileInput />
              <span className="grow truncate">
                {f.name}
                <small>{f.size ? size(f.size) : '文件大小未知，请先保存到手机'}</small>
              </span>
              <IconButton
                label="移除"
                icon={X}
                disabled={pending}
                onClick={() => (selected.length === 1 ? close() : set(selected.filter((v) => v !== f)))}
              />
            </div>
          ))}
        </Sheet>
      )}
    </section>
  )
}

export function ConvertOnPC({ online, inbox, toast, refresh, send }: Props & { send: () => void }) {
  const [open, choose] = useState(false)
  const [file, pick] = useState<Receipt>()
  const [format, set] = useState<Format>('mp4')
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  async function start() {
    if (!file || busy) return
    wait(true)
    fail('')
    try {
      const { added } = await call<{ added: string[] }>('pc.add', { items: [{ receipt: file.id, format }] })
      toast(added.length ? '转换已交给电脑' : '电脑正在处理相同任务')
      pick(undefined)
      await refresh()
    } catch (e) {
      fail(describeError(e))
    } finally {
      wait(false)
    }
  }
  return (
    <section>
      <div className="section-heading">
        <h1>电脑转换</h1>
        <button className="link" onClick={send}>
          <ArrowUpFromLine />
          发送新素材
        </button>
      </div>
      <div className="card studio-card">
        <Row
          title={file?.name || '选择已发送的文件'}
          body={file ? size(file.size) : '仅显示这台手机传来的素材'}
          icon={Laptop}
          disabled={!online || busy}
          onClick={() => choose(true)}
        />
        <Choice
          label="转换为"
          value={format}
          labels={formats}
          disabled={busy}
          change={(v) => set(v as Format)}
        />
        <p className="hint">使用电脑上的转换引擎，结果保存在电脑的下载目录。</p>
        {error && (
          <p className="err" role="alert">
            {error}
          </p>
        )}
        <button className="primary" onClick={file ? start : () => choose(true)} disabled={busy || !online}>
          {busy ? <LoaderCircle className="spin" /> : <ArrowRightLeft />}
          {file ? '在电脑上转换' : '选择素材'}
        </button>
      </div>
      {open && (
        <Sheet title="电脑已接收的素材" close={() => choose(false)}>
          {inbox.length ? (
            inbox.map((f) => (
              <Row
                key={f.id}
                icon={FileVideo}
                title={f.name}
                body={size(f.size) + ' · ' + date(f.createdAt)}
                onClick={() => {
                  pick(f)
                  set(isText(f) ? 'srt' : 'mp4')
                  fail('')
                  choose(false)
                }}
              />
            ))
          ) : (
            <>
              <Empty icon={Laptop} title="电脑还没有收到素材" body="先将手机上的视频、音频或字幕发送到电脑" />
              <button
                className="primary"
                onClick={() => {
                  choose(false)
                  send()
                }}
              >
                去发送文件
              </button>
            </>
          )}
        </Sheet>
      )}
    </section>
  )
}
