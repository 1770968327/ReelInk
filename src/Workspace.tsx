import { useEffect, useState } from 'react'
import { useIndicator, useReveal } from './transitions'
import { BrandIcon, MediaIllustration, SidebarArtwork } from './Brand'
import { Button } from './components/ui/button'
import { Badge } from './components/ui/badge'
import { Kbd, KbdGroup } from './components/ui/kbd'
import { Dialog, Icon, GlyphButton, type Glyph } from './control'
import type { Page } from './model'

const sections: [Page, string, Glyph][] = [
  ['download', '视频下载', 'download'],
  ['convert', '格式转换', 'arrow-right-left'],
  ['summary', 'AI 总结', 'sparkles'],
  ['library', '知识库', 'book-open'],
  ['history', '历史记录', 'history'],
]
const keys = [
  ['切换工作区', 'Ctrl', '1 – 5'],
  ['定位视频链接', 'Ctrl', 'L'],
  ['解析输入的链接', 'Ctrl', 'Enter'],
  ['收起或展开侧栏', 'Ctrl', 'B'],
  ['打开下载设置', 'Ctrl', ','],
  ['关闭菜单或对话框', 'Esc'],
  ['查看快捷键', 'F1'],
]

type Props = {
  page: Page
  navigate: (p: Page) => void
  engine: string
  error: string
  counts: Partial<Record<Page, number>>
  phoneOn: boolean
  preferences: () => void
  focusLink: () => void
}

export function Sidebar({ page, navigate, engine, error, counts, preferences, focusLink, phoneOn }: Props) {
  const [help, setHelp] = useState(false)
  const [slim, setSlim] = useState(() => {
    try {
      return window.localStorage.getItem('reelink.sidebar') === '1'
    } catch {
      return false
    }
  })
  const marker = useIndicator(page)
  const toggle = () => {
    setSlim(!slim)
    try {
      window.localStorage.setItem('reelink.sidebar', slim ? '0' : '1')
    } catch {
      /* Ephemeral webview. */
    }
  }
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.altKey ||
        event.shiftKey ||
        event.isComposing ||
        document.querySelector('dialog[open], [role="listbox"]')
      )
        return
      if (event.key === 'F1') {
        event.preventDefault()
        setHelp(true)
        return
      }
      if (!event.ctrlKey && !event.metaKey) return
      const key = event.key.toLowerCase()
      if (/^[1-5]$/.test(key)) navigate(sections[Number(key) - 1][0])
      else if (key === 'b') toggle()
      else if (key === ',') preferences()
      else if (key === 'l') focusLink()
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
  const message = error ? '引擎未连接' : engine ? '引擎就绪' : '正在连接'
  return (
    <>
      <a className="skip-link" href="#top">
        跳到主内容
      </a>
      <aside className="sidebar" data-slim={slim} aria-label="轻存">
        <div className="brand-strip">
          <a
            className="brand"
            aria-label="轻存 LiteSave，返回视频下载"
            title="轻存 LiteSave"
            href="#top"
            onClick={() => navigate('download')}
          >
            <BrandIcon />
            <div className="brand-text">
              <strong>轻存</strong>
              <span>LiteSave</span>
            </div>
          </a>
          <GlyphButton
            className="collapse-rail"
            size={16}
            icon={slim ? 'panel-left-open' : 'panel-left-close'}
            title={slim ? '展开侧栏' : '收起侧栏'}
            onClick={toggle}
          />
        </div>
        <nav className="app-navigation" aria-label="主导航">
          {sections.map(([key, label, glyph], i) => (
            <div key={key} className="nav-slot">
              {i === 3 && <div className="rail-rule" />}
              <Button
                variant="ghost"
                className="nav-link"
                title={label + '  Ctrl+' + (i + 1)}
                aria-keyshortcuts={'Control+' + (i + 1)}
                aria-label={label}
                aria-current={key === page ? 'page' : undefined}
                onClick={() => navigate(key)}
              >
                {page === key && <span ref={marker} aria-hidden="true" className="nav-ink" />}
                <Icon name={glyph} size={18} />
                <span className="nav-text">{label}</span>
                {!!counts[key] && (
                  <Badge className="rail-count" variant="secondary" title={String(counts[key])}>
                    {Number(counts[key]) > 99 ? '99+' : counts[key]}
                  </Badge>
                )}
              </Button>
            </div>
          ))}
        </nav>
        <div className="rail-art" aria-hidden="true">
          <SidebarArtwork />
        </div>
        <div className="sidebar-foot">
          <div className="side-actions">
            <Button
              variant="ghost"
              size="sm"
              aria-label="下载设置"
              title={phoneOn ? "设置 · 手机连接已开启" : "下载设置  Ctrl+,"}
              onClick={preferences}
              className="rail-settings"
              data-connected={phoneOn}
            >
              <Icon name="settings" size={17} />
              <span className="nav-text">设置</span>
            </Button>
            <GlyphButton icon="keyboard" size={17} title="快捷键" onClick={() => setHelp(true)} />
          </div>
          <div
            className="engine-status"
            data-ready={!!engine && !error}
            title={engine && !error ? 'yt-dlp ' + engine : message}
          >
            <i />
            <span>{message}</span>
            <small>v2.1.1</small>
          </div>
        </div>
      </aside>
      {help && (
        <Dialog title="键盘快捷键" close={() => setHelp(false)}>
          <dl className="shortcut-list">
            {keys.map(([name, ...chord]) => (
              <div className="flex items-center justify-between gap-3 py-3" key={name}>
                <dt>{name}</dt>
                <dd>
                  <KbdGroup>
                    {chord.map((key) => (
                      <Kbd key={key}>{key}</Kbd>
                    ))}
                  </KbdGroup>
                </dd>
              </div>
            ))}
          </dl>
        </Dialog>
      )}
    </>
  )
}

export function EmptyArt({ className = '' }: { className?: string }) {
  const drawing = useReveal('illustration', 0.28)
  return (
    <div ref={drawing} aria-hidden="true" className={'empty-art ' + className}>
      <MediaIllustration />
    </div>
  )
}
