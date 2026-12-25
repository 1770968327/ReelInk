import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode, MouseEventHandler } from 'react'
import { glyphs } from './glyphs'
import { Button } from './components/ui/button'
import { Switch as SettingSwitch } from './components/ui/switch'
import { Checkbox as OptionCheckbox } from './components/ui/checkbox'
import type { Clip, Format, Site, Settings } from './model'
import { names, formats, duration, qualityLabels, qualities } from './model'

export type Glyph = keyof typeof glyphs
export function Icon({
  name,
  size = 18,
  className = '',
}: {
  name: Glyph
  size?: number
  className?: string
}) {
  const Symbol = glyphs[name]
  return <Symbol aria-hidden="true" className={'glyph ' + className} size={size} strokeWidth={1.75} />
}
export const formatIcons: Record<Format, Glyph> = {
  mp4: 'clapperboard',
  mp3: 'music',
  srt: 'captions',
  cover: 'image',
}
export function SiteMark({ site, label = true }: { site: Site; label?: boolean }) {
  if (site === 'web')
    return (
      <span
        className="site web"
        title={names.web}
        role={label ? undefined : 'img'}
        aria-label={label ? undefined : names.web}
      >
        <Icon name="globe" size={16} />
        {label && <span className="site-label">{names.web}</span>}
      </span>
    )
  if (site === 'local' || site === 'saved')
    return (
      <span className="site">
        <Icon name="hard-drive" size={16} />
        {label && <span className="site-label">{names[site]}</span>}
      </span>
    )
  return (
    <span className={'site ' + site} title={label ? undefined : names[site]}>
      <img
        src={'./assets/icons/' + (site === 'douyin' ? 'tiktok' : site) + '.svg'}
        width={{ youtube: 256, x: 251, douyin: 256, bilibili: 208 }[site]}
        height={{ youtube: 180, x: 256, douyin: 290, bilibili: 186 }[site]}
        data-icon={site === 'douyin' ? 'tiktok' : site}
        alt={label && site !== 'x' ? '' : names[site]}
        className={'ic ic-20' + (site === 'x' ? ' ic-ink' : '')}
      />
      {label && site !== 'x' && <span className="site-label">{names[site]}</span>}
    </span>
  )
}
export function GlyphButton({
  icon,
  title,
  onClick,
  disabled,
  className = '',
  size = 18,
  children,
}: {
  icon: Glyph
  title: string
  onClick: MouseEventHandler<HTMLButtonElement>
  disabled?: boolean
  className?: string
  size?: number
  children?: ReactNode
}) {
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      type="button"
      className={'icon-button ' + className}
      aria-label={title}
      title={title}
      disabled={disabled}
      onClick={onClick}
    >
      <Icon name={icon} size={size} />
      {children}
    </Button>
  )
}
export function Checkbox({
  checked,
  set,
  children,
  disabled,
}: {
  checked: boolean
  set: (on: boolean) => void
  children: ReactNode
  disabled?: boolean
}) {
  return (
    <label className={'check' + (disabled ? ' is-disabled' : '')}>
      <OptionCheckbox
        checked={checked}
        disabled={disabled}
        onCheckedChange={(value) => set(value === true)}
      />
      <span>{children}</span>
    </label>
  )
}
export function Switch({ on, set, label }: { on: boolean; set: (v: boolean) => void; label: string }) {
  return <SettingSwitch aria-label={label} checked={on} onCheckedChange={set} />
}
type Option<T> = { value: T; label: string; icon?: Glyph; hint?: string }
export function Select<T extends string>({
  label,
  value,
  options,
  change,
  icon,
  disabled,
  compact = false,
  up = false,
}: {
  label: string
  value: T
  options: Option<T>[]
  change: (value: T) => void
  icon?: Glyph
  disabled?: boolean
  compact?: boolean
  up?: boolean
}) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [hover, setHover] = useState(0)
  const menu = useRef<HTMLUListElement>(null)
  const current = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  )
  const box = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  function toggle() {
    setOpen(!open)
    setHover(current)
  }
  useEffect(() => {
    if (!open) return
    const close = (e: Event) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('focusin', close)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('focusin', close)
    }
  }, [open])
  // A top-layer popover stays out of the dialog's scrollable layout but inside
  // its focus trap. Only the list itself should scroll when navigating by key.
  useLayoutEffect(() => {
    const list = menu.current
    const trigger = button.current
    if (!open || !list || !trigger) return
    if (typeof list.showPopover === 'function' && !list.matches(':popover-open')) list.showPopover()
    const place = () => {
      const rect = trigger.getBoundingClientRect()
      const width = document.documentElement.clientWidth
      const height = document.documentElement.clientHeight
      const gap = 6
      const inset = 10
      const below = height - rect.bottom - gap - inset
      const top = rect.top - inset - gap
      const available = Math.min(294, Math.floor(height * 0.48))
      const w = Math.min(Math.max(rect.width, 155), width - 2 * inset)
      list.style.width = w + 'px'
      const above = (up || below < Math.min(available, list.scrollHeight + 2)) && top > below
      list.style.maxHeight = Math.max(0, Math.min(available, above ? top : below)) + 'px'
      list.style.left = Math.max(inset, Math.min(rect.right - w, width - w - inset)) + 'px'
      list.style.top = (above ? rect.top - gap - list.offsetHeight : rect.bottom + gap) + 'px'
    }
    place()
    // Scrolling an already focused trigger into view may deliver a scroll
    // event *after* it was clicked. Reposition it until it actually leaves
    // the scrollport. An unrelated pane or the option list can scroll freely.
    const onScroll = (event: Event) => {
      const parent = event.target
      if (!(parent instanceof Element) || !parent.contains(trigger)) return
      const rect = trigger.getBoundingClientRect()
      const bounds = parent.getBoundingClientRect()
      const middle = rect.top + rect.height / 2
      if (middle < bounds.top || middle > bounds.bottom) setOpen(false)
      else place()
    }
    const dialog = trigger.closest('dialog')
    dialog?.addEventListener('animationend', place)
    window.addEventListener('resize', place)
    document.addEventListener('scroll', onScroll, true)
    return () => {
      window.removeEventListener('resize', place)
      dialog?.removeEventListener('animationend', place)
      document.removeEventListener('scroll', onScroll, true)
    }
  }, [open, up, options.length])
  useLayoutEffect(() => {
    if (!open || !menu.current) return
    const list = menu.current
    const item = document.getElementById(id + '-' + hover)
    if (!item) return
    if (item.offsetTop < list.scrollTop) list.scrollTop = item.offsetTop
    else if (item.offsetTop + item.offsetHeight > list.scrollTop + list.clientHeight)
      list.scrollTop = item.offsetTop + item.offsetHeight - list.clientHeight
  }, [open, hover, id])
  function pick(v: T) {
    change(v)
    setOpen(false)
    button.current?.focus({ preventScroll: true })
  }
  const glyph = icon || options[current]?.icon
  return (
    <div ref={box} className={'select' + (compact ? ' compact' : '') + (open ? ' expanded' : '')}>
      <label htmlFor={id} className={compact ? 'visually-hidden' : 'label'}>
        {label}
      </label>
      <button
        ref={button}
        id={id}
        type="button"
        disabled={disabled || !options.length}
        className="select-button"
        role="combobox"
        aria-expanded={open}
        aria-controls={id + '-options'}
        aria-activedescendant={open ? id + '-' + hover : undefined}
        onClick={toggle}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && open) {
            e.preventDefault()
            e.stopPropagation()
            setOpen(false)
            return
          }
          if (e.key === 'Tab') {
            setOpen(false)
            return
          }
          if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) {
            e.preventDefault()
            if (!open) toggle()
            else
              setHover((h) =>
                e.key === 'Home'
                  ? 0
                  : e.key === 'End'
                    ? options.length - 1
                    : (h + (e.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length,
              )
          }
          if ((e.key === 'Enter' || e.key === ' ') && open) {
            e.preventDefault()
            pick(options[hover].value)
          }
        }}
      >
        {glyph && <Icon name={glyph} size={17} />}
        <span>{options[current]?.label ?? '无可用格式'}</span>
        <Icon name="chevron-down" className="chevron" size={16} />
      </button>
      {open && (
        <ul
          ref={menu}
          popover={typeof HTMLElement.prototype.showPopover === 'function' ? 'manual' : undefined}
          className="option-menu"
          id={id + '-options'}
          role="listbox"
          aria-label={label}
        >
          {options.map(({ value: v, icon: g, label: caption, hint }, i) => (
            <li
              key={v}
              role="option"
              aria-selected={v === value}
              id={id + '-' + i}
              className={i === hover ? 'hovered' : ''}
              onMouseDown={(e) => e.preventDefault()}
              onMouseMove={() => setHover(i)}
              onClick={() => pick(v)}
            >
              {g && <Icon name={g} size={17} />}
              <span>{caption}</span>
              {hint && <small>{hint}</small>}
              {v === value && <Icon name="check" size={16} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
export function MediaFields({
  settings,
  change,
  available,
  local,
}: {
  settings: Settings
  change: (patch: Partial<Settings>) => void
  available: Format[]
  local: boolean
}) {
  const choices = qualities.includes(settings.quality) ? qualities : [...qualities, settings.quality]
  return (
    <div className="field-pair">
      <Select
        label={local ? '转换为' : '保存格式'}
        value={settings.format}
        options={available.map((v) => ({ value: v, label: formats[v], icon: formatIcons[v] }))}
        change={(v) => change({ format: v })}
      />
      {!local && settings.format === 'mp4' ? (
        <Select
          label="视频画质"
          value={settings.quality}
          options={choices.map((v) => ({ value: v, label: qualityLabels[v] ?? v + 'p' }))}
          icon="monitor"
          change={(v) => change({ quality: v })}
        />
      ) : (
        <div className="fixed-field">
          <span className="label">输出方式</span>
          <div>
            <Icon name={local ? 'hard-drive' : 'file-down'} size={17} />
            {
              {
                mp4: '优先无损封装',
                mp3: '高品质音频',
                cover: local ? '提取画面' : '原始图片',
                srt: '文本字幕',
              }[settings.format]
            }
          </div>
        </div>
      )}
    </div>
  )
}
export function Thumb({ clip, format = 'mp4' }: { clip: Clip; format?: Format }) {
  const [bad, setBad] = useState(false)
  const url = clip.thumbnail?.replace(/^http:\/\//, 'https://')
  return (
    <span className="thumb">
      {url && !bad ? (
        <img
          src={url}
          width={320}
          height={180}
          loading="lazy"
          alt=""
          onError={() => setBad(true)}
          referrerPolicy="no-referrer"
        />
      ) : (
        <Icon name={formatIcons[format]} size={23} />
      )}
      {clip.duration > 0 && <span className="duration">{duration(clip.duration)}</span>}
    </span>
  )
}
export function Dialog({
  title,
  children,
  close,
  large = false,
  headingActions,
}: {
  title: string
  children: ReactNode
  close: () => void
  large?: boolean
  headingActions?: ReactNode
}) {
  const box = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const node = box.current!
    node.showModal()
    return () => node.close()
  }, [])
  return (
    <dialog
      aria-labelledby={id}
      className={large ? 'large' : ''}
      ref={box}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === box.current && e.clientX !== 0) close()
      }}
    >
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id={id}>{title}</h2>
          {headingActions}
          <GlyphButton title="关闭" icon="x" onClick={close} />
        </div>
        {children}
      </div>
    </dialog>
  )
}
