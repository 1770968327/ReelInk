import { useCallback, useEffect, useState } from 'react'
import { useReveal } from './transitions'
import { BrandIcon, MediaIllustration } from './Brand'
import { Button } from './components/ui/button'
import { Badge } from './components/ui/badge'
import { Kbd, KbdGroup } from './components/ui/kbd'
import { Dialog, Icon, Switch, type Glyph } from './control'
import { message as errorMessage, type Page } from './model'
import { AnimatePresence, motion, MotionConfig } from 'motion/react'
import {
  ChevronRight,
  Cpu,
  Droplet,
  Keyboard,
  Moon,
  Palette,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  SlidersHorizontal,
  Smartphone,
  Sun,
  Focus,
} from 'lucide-react'
import { toggleTheme } from './typography'
import type { PreferenceTab } from './Preferences'
import { QuickView, type Destination, type ResultsProps } from './WorkspaceResults'
import { useWallpaper } from './Wallpapers'
import { usePreference } from './hooks'

const sections: [Page, string, Glyph][] = [
  ['download', '视频下载', 'download'],
  ['convert', '格式转换', 'arrow-right-left'],
  ['summary', 'AI 总结', 'sparkles'],
  ['library', '知识库', 'book-open'],
  ['history', '历史记录', 'history'],
]
const keys = [
  ['切换工作区', 'Ctrl', '1 – 5'],
  ['搜索任务与笔记', 'Ctrl', 'K'],
  ['定位视频链接', 'Ctrl', 'L'],
  ['解析输入的链接', 'Ctrl', 'Enter'],
  ['收起或展开侧栏', 'Ctrl', 'B'],
  ['打开下载设置', 'Ctrl', ','],
  ['关闭菜单或对话框', 'Esc'],
  ['查看快捷键', 'F1'],
]

type Props = ResultsProps & {
  page: Page
  navigate: (p: Page) => void
  engine: string
  error: string
  counts: Partial<Record<Page, number>>
  phoneOn: boolean
  preferences: (tab?: PreferenceTab) => void
  aiSettings: () => void
  search: () => void
  toast: (message: string) => void
}

export function Sidebar(props: Props) {
  const { page, navigate, engine, error, counts, preferences, focusLink, phoneOn, aiSettings, toast } = props
  const [help, setHelp] = useState(false)
  const [fly, setFly] = useState<{ target: Destination; anchor: HTMLButtonElement }>()
  const [folded, fold] = usePreference('reelink.sidebar', '0')
  const { clear, setClear, current, sidebarStyle } = useWallpaper()
  const [focus, quiet] = usePreference('reelink.focusMode', '0')
  const [compact, setCompact] = useState(() => window.matchMedia?.('(max-width:930px)').matches ?? false)
  const [expanded, expand] = useState(false)
  const slim = compact ? !expanded : folded === '1'
  useEffect(() => {
    const media = window.matchMedia?.('(max-width:930px)')
    if (!media) return
    const resize = () => {
      setCompact(media.matches)
      expand(false)
    }
    media.addEventListener('change', resize)
    return () => media.removeEventListener('change', resize)
  }, [])
  useEffect(() => {
    if (!expanded) return
    const collapse = (e: Event) => {
      if (!(e.target as HTMLElement).closest('.sidebar,.quick-view,dialog')) expand(false)
    }
    document.addEventListener('pointerdown', collapse)
    return () => document.removeEventListener('pointerdown', collapse)
  }, [expanded])
  const toggle = () => (compact ? expand(!expanded) : fold(slim ? '0' : '1'))
  const closeFly = useCallback(() => setFly(undefined), [])
  const finishQuickView = useCallback(() => {
    setFly(undefined)
    expand(false)
  }, [])
  const ready = !!engine && !error
  function theme() {
    try {
      toggleTheme()
    } catch (e) {
      toast(errorMessage(e))
    }
  }
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (fly && event.key === 'Escape') {
        event.preventDefault()
        fly.anchor.focus()
        closeFly()
        return
      }
      if (
        event.defaultPrevented ||
        event.altKey ||
        event.shiftKey ||
        event.isComposing ||
        document.querySelector('dialog[open], [role="listbox"]')
      )
        return
      if (event.key === 'Escape' && expanded) {
        expand(false)
        return
      }
      if (event.key === 'F1') {
        event.preventDefault()
        closeFly()
        setHelp(true)
        return
      }
      if (!event.ctrlKey && !event.metaKey) return
      const key = event.key.toLowerCase()
      if (/^[1-5]$/.test(key)) {
        expand(false)
        navigate(sections[Number(key) - 1][0])
      } else if (key === 'b') toggle()
      else if (key === ',') preferences()
      else if (key === 'k') {
        expand(false)
        props.search()
      } else if (key === 'l') {
        expand(false)
        focusLink()
      } else return
      closeFly()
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
      <MotionConfig reducedMotion="user">
        <aside
          className="sidebar"
          data-custom-wall={current.id === 'custom'}
          data-slim={slim}
          data-clear={clear}
          data-focus={focus === '1'}
          aria-label="轻存"
          style={sidebarStyle}
        >
          <div className="rail-tools">
            <a
              className="brand"
              aria-label="轻存 LiteSave，返回视频下载"
              title="轻存 LiteSave"
              href="#top"
              onClick={() => {
                expand(false)
                navigate('download')
              }}
            >
              <BrandIcon />
            </a>
            <button
              aria-label="手机连接"
              title={phoneOn ? '手机连接已开启' : '手机连接'}
              data-connected={phoneOn}
              onClick={() => preferences('phone')}
            >
              <Smartphone />
            </button>
            <button aria-label="组件状态" title="组件状态" onClick={() => preferences('parts')}>
              <Cpu />
            </button>
            <button aria-label="打开 AI 设置" title="AI 设置" onClick={aiSettings}>
              <SlidersHorizontal />
            </button>
            <button aria-label="外观设置" title="外观" onClick={() => preferences('appearance')}>
              <Palette />
            </button>
            <button
              className="theme-button"
              onClick={theme}
              title="切换浅色 / 深色主题"
              aria-label="切换主题"
            >
              <Sun className="graphite-art" />
              <Moon className="mist-art" />
            </button>
            <button
              className="rail-settings"
              title="下载设置  Ctrl+,"
              aria-label="下载设置"
              onClick={() => preferences('download')}
            >
              <Settings />
            </button>
            <button title="快捷键  F1" aria-label="快捷键" onClick={() => setHelp(true)}>
              <Keyboard />
            </button>
          </div>
          <div className="side-panel">
            <div className="brand-strip" data-tauri-drag-region="deep">
              <div className="brand-text">
                <strong>轻存</strong>
                <span>LiteSave</span>
              </div>
              <button
                className="collapse-rail"
                title={slim ? '展开侧栏' : '收起侧栏'}
                aria-label={slim ? '展开侧栏' : '收起侧栏'}
                onClick={toggle}
              >
                {slim ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
              </button>
            </div>
            <div className="nav-caption">
              工作区 <span>WORKSPACE</span>
            </div>
            <nav className="app-navigation" aria-label="主导航">
              {sections.map(([key, label, glyph], i) => {
                const current = page === key
                return (
                  <div key={key} className="nav-slot" data-current={current}>
                    {current && (
                      <motion.span
                        aria-hidden
                        className="nav-ink"
                        layoutId="active-nav-pill"
                        transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                      />
                    )}
                    <Button
                      variant="ghost"
                      className="nav-link"
                      title={label + '  Ctrl+' + (i + 1)}
                      aria-keyshortcuts={'Control+' + (i + 1)}
                      aria-label={label}
                      aria-current={current ? 'page' : undefined}
                      onClick={() => {
                        closeFly()
                        expand(false)
                        navigate(key)
                      }}
                    >
                      <Icon name={glyph} size={18} />
                      <span className="nav-text">{label}</span>
                      {!!counts[key] && (
                        <Badge className="rail-count" variant="secondary" title={String(counts[key])}>
                          {Number(counts[key]) > 99 ? '99+' : counts[key]}
                        </Badge>
                      )}
                    </Button>
                    {(key === 'library' || key === 'history') && (
                      <button
                        className="quick-trigger"
                        title={label + '速览'}
                        aria-label={label + '速览'}
                        aria-haspopup="dialog"
                        aria-expanded={fly?.target === key}
                        aria-controls={fly?.target === key ? 'quick-' + key : undefined}
                        onClick={(e) => {
                          setFly(fly?.target === key ? undefined : { target: key, anchor: e.currentTarget })
                        }}
                      >
                        <ChevronRight size={16} />
                      </button>
                    )}
                  </div>
                )
              })}
            </nav>
            <div className="nav-caption">
              偏好 <span>PREFERENCES</span>
            </div>
            <label className="glass-setting" title="清透玻璃">
              <Droplet size={17} />
              <span>清透玻璃</span>
              <Switch label="清透玻璃" on={clear} set={setClear} />
            </label>
            <label className="glass-setting" title="专注模式">
              <Focus size={17} />
              <span>专注模式</span>
              <Switch label="专注模式" on={focus === '1'} set={(v) => quiet(v ? '1' : '0')} />
            </label>
            <div className="sidebar-foot">
              <div className="engine-status" data-ready={ready} title={ready ? 'yt-dlp ' + engine : message}>
                <i />
                <span>{message}</span>
                <small>v2.1.2</small>
              </div>
            </div>
          </div>
        </aside>
        <AnimatePresence>
          {fly && (
            <QuickView
              key={fly.target}
              {...fly}
              data={props}
              close={closeFly}
              finish={finishQuickView}
              navigate={navigate}
            />
          )}
        </AnimatePresence>
      </MotionConfig>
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
