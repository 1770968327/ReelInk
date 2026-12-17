import { Checkbox, Icon, SiteMark, Thumb } from './control'
import { clipKey, size, displayUrl, type Format } from './model'
import type { Probe } from './hooks'

export function Preview({
  probe,
  back,
  start,
  retry,
  format,
  quality,
  onQuality,
  disabled,
  saving,
  analysis,
}: {
  probe: Probe
  back: () => void
  start: () => void
  retry: () => void
  format: Format
  quality: string
  onQuality: (value: string) => void
  disabled: boolean
  saving: boolean
  analysis?: React.ReactNode
}) {
  const { batch, clips, selected, selection, select, busy } = probe
  if (!batch) return null
  const errors = Object.entries(batch.failures)
  const local = batch.local
  const single = clips.length === 1 && !busy && !errors.length
  const Row = single ? 'div' : 'label'
  const all = selected.length === clips.length
  return (
    <div className="preview pane-in">
      <div className="board-head">
        <h2>
          {local ? '待转换文件' : '解析结果'}
          <span className="count">{clips.length}</span>
        </h2>
        <button className="text-button" onClick={back} disabled={saving}>
          <Icon name={busy ? 'x' : 'arrow-left'} size={16} />
          {busy ? '停止解析' : '返回队列'}
        </button>
      </div>
      {busy && (
        <div role="status" className="probe-progress">
          <Icon name="loader-circle" className="spin" size={17} />
          {local ? '正在读取文件…' : '正在解析链接…'}
          <span>
            {batch.done} / {batch.urls.length}
          </span>
        </div>
      )}
      {!single && clips.length > 0 && (
        <div className="multi-bar">
          <Checkbox checked={all} set={(v) => select(new Set(v ? clips.slice(0, 200).map(clipKey) : []))}>
            全选
          </Checkbox>
          <span>
            已选 {selected.length} 项{clips.length > 200 ? '，每次最多 200 项' : ''}
          </span>
        </div>
      )}
      <div className="flex-scroll preview-list">
        {clips.some((c) => c.truncated) && <p className="notice">列表过长，本次只显示前 200 项。</p>}
        {busy && !clips.length && !errors.length && (
          <div className="skeletons" aria-hidden="true">
            {[1, 2, 3].map((i) => (
              <div className="skeleton" key={i}>
                <div />
                <i />
                <i />
              </div>
            ))}
          </div>
        )}
        {clips.map((c) => {
          const key = clipKey(c)
          const checked = selection.has(key)
          const info = [
            c.author,
            c.resolution || (c.qualities?.length ? '最高 ' + c.qualities[0] + 'p' : ''),
            c.filesize ? size(c.filesize) : '',
          ].filter(Boolean)
          return (
            <Row
              key={key}
              className={'preview-row' + (single ? ' single' : '') + (checked ? '' : ' deselected')}
            >
              {!single && (
                <input
                  aria-label={'选择 ' + c.title}
                  type="checkbox"
                  className="m-check"
                  checked={checked}
                  disabled={!checked && selected.length >= 200}
                  onChange={() =>
                    select((s) => {
                      const v = new Set(s)
                      if (v.has(key)) v.delete(key)
                      else v.add(key)
                      return v
                    })
                  }
                />
              )}
              <Thumb clip={c} format={format} />
              <span className="clip-meta">
                <strong className="clip-title" title={c.title}>
                  {c.title}
                </strong>
                <span className="clip-sub">
                  <SiteMark site={c.platform} />
                  {info.map((v, i) => (
                    <span key={i} title={String(v)}>
                      {v}
                    </span>
                  ))}
                </span>
                {single && !local && c.qualities && c.qualities.length > 0 && format === 'mp4' && (
                  <span className="resolutions" role="group" aria-label="可选画质">
                    {c.qualities.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={q > 8192 || saving}
                        aria-pressed={quality === String(q)}
                        onClick={() => onQuality(String(q))}
                      >
                        {q}p
                      </button>
                    ))}
                  </span>
                )}
                {single && local && (
                  <span className="path-text" title={c.url}>
                    {c.url}
                  </span>
                )}
              </span>
            </Row>
          )
        })}
        {errors.map(([i, error]) => (
          <div className="issue" key={i}>
            <Icon name="circle-alert" size={18} />
            <div>
              <strong>{error}</strong>
              <span>{displayUrl(batch.urls[Number(i)])}</span>
            </div>
          </div>
        ))}
        {!!errors.length && !busy && (
          <button className="text-button retry" onClick={retry}>
            <Icon name="rotate-cw" size={16} />
            重新解析
          </button>
        )}
      </div>
      {!!clips.length && (
        <div className="preview-bottom">
          {analysis}
          {!local && format === 'mp4' && (
            <p className="notice">
              <Icon name="info" size={16} />
              {selected.length && selected.every((c) => c.watermark === 'unmarked')
                ? '视频源标注为无水印，画面内的作者标识会保留。'
                : '已排除标注带水印的版本，画面内是否有水印仍需核对。'}
            </p>
          )}
          {local && disabled && selected.length > 0 && (
            <p className="notice">所选文件没有共同的输出格式，请分批转换。</p>
          )}
          <button
            type="button"
            disabled={disabled || busy || !selected.length || saving}
            onClick={start}
            className="btn btn--primary wide"
          >
            <Icon
              name={saving ? 'loader-circle' : local ? 'arrow-right-left' : 'download'}
              className={saving ? 'spin' : ''}
            />
            {saving ? '正在添加…' : local ? '开始转换' : '开始下载'}
            {selected.length > 1 ? '（' + selected.length + '）' : ''}
          </button>
        </div>
      )}
    </div>
  )
}
