import { useState } from 'react'
import {
  ArrowDownToLine,
  ArrowRight,
  CheckCheck,
  Clapperboard,
  ClipboardPaste,
  Globe2,
  Link2,
  LoaderCircle,
  MonitorPlay,
  SlidersHorizontal,
  Square,
  X,
} from 'lucide-react'
import { duration, formats, names, qualityLabels, qualities, sites, type Clip } from '../../src/model'
import { call, describeError, type Choices } from './bridge'
import { Field, IconButton, Platform, Row, Sheet, Switch, Tick } from './ui'

export type Preview = { clips: Clip[]; warnings: string[] }
export type DownloadSheet = 'format' | 'quality' | 'extras'
export function Composer({
  text,
  change,
  options,
  sheet,
  busy,
  go,
  toast,
  issue,
  remote = false,
}: {
  remote?: boolean
  text: string
  change: (value: string) => void
  options: Choices
  sheet: (s: DownloadSheet) => void
  busy: string
  go: () => void
  toast: (t: string) => void
  issue: string
}) {
  const paste = async () => {
    try {
      const raw = await call<string>('paste')
      if (!raw?.trim()) return toast('剪贴板中没有文字')
      change((text.trim() ? text.trim() + '\n' : '') + raw.trim())
    } catch (e) {
      toast(describeError(e))
    }
  }
  const media = ['mp4', 'mp3'].includes(options.format)
  const extras = [
    options.playlist && '展开合集',
    media && options.subtitles && '字幕',
    media && options.cover && '封面',
  ].filter(Boolean)
  return (
    <>
      <div className="section-heading intro">
        <h1>{remote ? '电脑下载' : '视频下载'}</h1>
        <button className="subtle" onClick={() => sheet('extras')}>
          <SlidersHorizontal />
          {extras.length ? '选项 · ' + extras.length : '下载选项'}
        </button>
      </div>
      <div className="card composer">
        <div className="platforms">
          {sites.map((s) => (
            <Platform key={s} site={s} label={s !== 'x'} />
          ))}
          <span className="platform">
            <Globe2 />
            其他网站
          </span>
        </div>
        <div className="paste">
          <div className="textbox">
            <Link2 />
            <textarea
              value={text}
              aria-label="视频链接"
              autoCorrect="off"
              spellCheck={false}
              placeholder="粘贴视频链接、分享文案或 BV 号"
              rows={3}
              maxLength={32000}
              onChange={(e) => change(e.target.value)}
            />
          </div>
          <div className="paste-foot">
            <button className="link" onClick={paste}>
              <ClipboardPaste />
              粘贴链接
            </button>
            {text ? (
              <IconButton icon={X} label="清空链接" onClick={() => change('')} />
            ) : (
              <span>支持多条链接</span>
            )}
          </div>
        </div>
        {issue && (
          <p className="err" role="alert">
            {issue}
          </p>
        )}
        <div className="field-grid">
          <Field
            icon={Clapperboard}
            label="保存格式"
            value={formats[options.format]}
            onClick={() => sheet('format')}
          />
          <Field
            icon={MonitorPlay}
            label="视频画质"
            value={options.format === 'mp4' ? qualityLabels[options.quality] : '自动'}
            disabled={options.format !== 'mp4'}
            onClick={() => sheet('quality')}
          />
        </div>
        <button className={'primary parse' + (busy ? ' busy' : '')} onClick={go}>
          {busy ? (
            <>
              <LoaderCircle className="spin" />
              {busy}
              <Square />
            </>
          ) : (
            <>
              {remote ? '在电脑上解析' : '解析链接'}
              <ArrowRight />
            </>
          )}
        </button>
      </div>
    </>
  )
}
export function Extras({
  value,
  save,
  close,
  remote = false,
}: {
  remote?: boolean
  value: Choices
  save: (v: Partial<Choices>) => void
  close: () => void
}) {
  const media = ['mp4', 'mp3'].includes(value.format)
  const [draft, set] = useState(value)
  return (
    <Sheet
      title="下载选项"
      close={close}
      foot={
        <button
          className="primary"
          onClick={() => {
            save(draft)
            close()
          }}
        >
          完成
        </button>
      }
    >
      {(
        [
          ['playlist', '展开合集与分 P', '解析后选择需要的条目。'],
          ['cover', '同时保存封面', '适用于视频和音频任务。'],
          ['subtitles', '同时下载字幕', '有可用字幕时保存为 SRT 文件。'],
        ] as const
      ).map(([key, title, body]) => (
        <Row
          key={key}
          title={title}
          icon={key === 'playlist' ? CheckCheck : key === 'cover' ? Clapperboard : MonitorPlay}
          body={body}
          extra={<Switch on={draft[key]} />}
          disabled={!media && key !== 'playlist'}
          onClick={() => set({ ...draft, [key]: !draft[key] })}
        />
      ))}
      <p className="hint">
        {remote
          ? '成品保存在电脑的下载目录。完成后可以在手机的电脑队列里选择接收。'
          : '视频和字幕保存在 Movies/LiteSave，音频保存在 Music/LiteSave，封面在 Pictures/LiteSave。'}
      </p>
    </Sheet>
  )
}
export function Results({
  result,
  options,
  close,
  submit,
  remote = false,
}: {
  remote?: boolean
  result: Preview
  options: Choices
  close: () => void
  submit: (items: Clip[], quality: string) => Promise<void>
}) {
  const [quality, pickQuality] = useState(options.quality)
  const [chosen, set] = useState<number[]>(result.clips.map((_, i) => i).slice(0, 100))
  const [busy, wait] = useState(false)
  const [issue, error] = useState('')
  const clips = result.clips
  async function commit() {
    if (busy || !chosen.length) return
    wait(true)
    try {
      await submit(
        clips.filter((_, i) => chosen.includes(i)),
        quality,
      )
    } catch (e) {
      error(describeError(e))
    } finally {
      wait(false)
    }
  }
  const all = chosen.length === Math.min(100, clips.length)
  return (
    <Sheet
      title={'解析结果 · ' + clips.length}
      close={() => !busy && close()}
      foot={
        <>
          {issue && <p className="err">{issue}</p>}
          <button className="primary" onClick={commit} disabled={!chosen.length || busy}>
            <ArrowDownToLine />
            {busy ? '正在添加' : (remote ? '下载到电脑 · ' : '下载到手机 · ') + chosen.length + ' 项'}
          </button>
        </>
      }
    >
      <div className="selection">
        <span>
          {formats[options.format]}
          {options.format === 'mp4' && (
            <>
              {' '}
              ·{' '}
              <select
                aria-label="确认画质"
                className="link"
                value={quality}
                onChange={(e) => pickQuality(e.target.value)}
              >
                {qualities.map((v) => (
                  <option key={v} value={v}>
                    {qualityLabels[v]}
                  </option>
                ))}
              </select>
            </>
          )}
        </span>
        {clips.length > 1 && (
          <button className="link" onClick={() => set(all ? [] : clips.slice(0, 100).map((_, i) => i))}>
            {all ? '取消全选' : clips.length > 100 ? '选择前 100 项' : '全选'}
          </button>
        )}
      </div>
      {result.warnings.map((w, i) => (
        <p className="err" key={i}>
          {w}
        </p>
      ))}
      {clips.map((c, i) => (
        <button
          className="clip"
          key={i}
          aria-pressed={chosen.includes(i)}
          onClick={() => {
            if (chosen.includes(i)) set(chosen.filter((n) => n !== i))
            else if (chosen.length < 100) set([...chosen, i])
            else error('一次最多添加 100 项。')
          }}
        >
          <div className="source-box">
            <Platform site={c.platform} />
          </div>
          <span className="grow">
            <b>{c.title || names[c.platform]}</b>
            <small>
              {[
                c.author || names[c.platform],
                c.duration ? duration(c.duration) : '',
                c.qualities?.length ? '最高 ' + Math.max(...c.qualities) + 'p' : '',
              ]
                .filter(Boolean)
                .join(' · ')}
            </small>
          </span>
          <Tick on={chosen.includes(i)} />
        </button>
      ))}
      <p className="hint">实际画质以片源为准。只下载你有权保存的内容。</p>
    </Sheet>
  )
}
