import { createPortal } from 'react-dom'
import { useEffect, useRef, type ReactNode } from 'react'
import { Check, ChevronDown, ChevronRight, Globe2, FileVideo, X, type LucideIcon } from 'lucide-react'
import { names, type Site } from '../../src/model'
import youtube from '../../public/reelink/assets/icons/youtube.svg'
import bilibili from '../../public/reelink/assets/icons/bilibili.svg'
import douyin from '../../public/reelink/assets/icons/tiktok.svg'
import x from '../../public/reelink/assets/icons/x.svg'
import mist from '../../public/reelink/brand/mist.svg'
import graphite from '../../public/reelink/brand/graphite.svg'

export function Brand({ dark }: { dark: boolean }) {
  return (
    <div className="brand">
      <img src={dark ? graphite : mist} alt="" />
      <b>轻存</b>
      <span>LiteSave</span>
    </div>
  )
}
export function Platform({ site, label = false }: { site: Site; label?: boolean }) {
  const icons = { youtube, bilibili, douyin, x }
  const icon =
    site === 'local' ? <FileVideo /> : site === 'web' ? <Globe2 /> : <img src={icons[site]} alt="" />
  return (
    <span className={'platform platform-' + site}>
      {icon}
      {label && names[site]}
    </span>
  )
}
export function IconButton({
  icon: Icon,
  label,
  onClick,
  disabled,
  extra = '',
}: {
  icon: LucideIcon
  label: string
  onClick: () => void
  disabled?: boolean
  extra?: string
}) {
  return (
    <button className={'icon-button ' + extra} aria-label={label} onClick={onClick} disabled={disabled}>
      <Icon />
    </button>
  )
}
export function Field({
  icon: Icon,
  label,
  value,
  onClick,
  disabled = false,
}: {
  icon: LucideIcon
  label: string
  value: string
  onClick: () => void
  disabled?: boolean
}) {
  return (
    <button className="field" onClick={onClick} disabled={disabled}>
      <span className="field-name">
        <Icon />
        {label}
      </span>
      <span className="field-value">
        <span className="truncate">{value}</span>
        <ChevronDown />
      </span>
    </button>
  )
}
export function Row({
  icon: Icon,
  title,
  body,
  extra,
  onClick,
  disabled = false,
  danger = false,
}: {
  icon: LucideIcon
  title: string
  body?: ReactNode
  extra?: ReactNode
  onClick: () => void
  disabled?: boolean
  danger?: boolean
}) {
  return (
    <button className={'row' + (danger ? ' danger' : '')} onClick={onClick} disabled={disabled}>
      <Icon />
      <span className="grow">
        <span>{title}</span>
        {body && <small>{body}</small>}
      </span>
      {extra ?? <ChevronRight />}
    </button>
  )
}
export function Switch({ on }: { on: boolean }) {
  return (
    <span className={'switch' + (on ? ' checked' : '')} aria-hidden>
      <i />
    </span>
  )
}
export function Tick({ on }: { on: boolean }) {
  return (
    <span className={'tick' + (on ? ' checked' : '')} aria-hidden>
      {on && <Check />}
    </span>
  )
}
export function Sheet({
  title,
  close,
  children,
  foot,
}: {
  title: string
  close: () => void
  children: ReactNode
  foot?: ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  const current = useRef(close)
  current.current = close
  useEffect(() => {
    window.dispatchEvent(new Event('ink.sheet'))
    const parent = window.inkDismiss
    const dismiss = () => current.current()
    window.inkDismiss = dismiss
    document.querySelector('main')?.classList.add('panel-open')
    const prev = document.activeElement as HTMLElement | null
    ref.current?.focus({ preventScroll: true })
    return () => {
      if (window.inkDismiss === dismiss) window.inkDismiss = parent
      if (!parent) document.querySelector('main')?.classList.remove('panel-open')
      prev?.focus({ preventScroll: true })
    }
  }, [])
  return createPortal(
    <div
      className="shade"
      onClick={(e) => {
        if (e.currentTarget === e.target) close()
      }}
    >
      <div
        className="sheet"
        role="dialog"
        tabIndex={-1}
        ref={ref}
        aria-modal="true"
        aria-label={title}
        onKeyDown={(e) => {
          if (e.key === 'Escape') close()
        }}
      >
        <header>
          <h2>{title}</h2>
          <IconButton icon={X} label="关闭" onClick={close} />
        </header>
        <div className="sheet-body">{children}</div>
        {foot && <div className="sheet-foot">{foot}</div>}
      </div>
    </div>,
    document.querySelector('.app')!,
  )
}
export function Options({
  title,
  value,
  labels,
  onChange,
  close,
}: {
  title: string
  value: string
  labels: Record<string, string>
  onChange: (s: string) => void
  close: () => void
}) {
  return (
    <Sheet title={title} close={close}>
      {Object.entries(labels)
        .sort(([a], [b]) =>
          value === 'best' || 'best' in labels ? (Number(b) || 9999) - (Number(a) || 9999) : 0,
        )
        .map(([k, text]) => (
          <button
            key={k}
            className={'option' + (value === k ? ' chosen' : '')}
            onClick={() => {
              onChange(k)
              close()
            }}
          >
            {text}
            {value === k && <Check />}
          </button>
        ))}
    </Sheet>
  )
}
export function Empty({ icon: Icon, title, body }: { icon: LucideIcon; title: string; body: string }) {
  return (
    <div className="empty">
      <div className="empty-art">
        <span />
        <i />
        <Icon />
      </div>
      <b>{title}</b>
      <p>{body}</p>
    </div>
  )
}
