import { useEffect, useState } from 'react'
import { isTauri } from '@tauri-apps/api/core'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { Copy, Minus, Search, Square, X } from 'lucide-react'

type Props = { search: () => void; toast: (message: string) => void }

function WindowControls({ toast }: Pick<Props, 'toast'>) {
  const [app] = useState(getCurrentWindow)
  const [maximized, setMaximized] = useState(false)
  useEffect(() => {
    // Also follow native snapping, double-clicks and Win + arrow shortcuts.
    const sync = () =>
      void app
        .isMaximized()
        .then(setMaximized)
        .catch(() => {})
    sync()
    window.addEventListener('resize', sync)
    return () => window.removeEventListener('resize', sync)
  }, [app])
  const run = (action: () => Promise<void>) => () => {
    void action().catch(() => toast('窗口操作失败，请重试。'))
  }
  const label = maximized ? '还原窗口' : '最大化'
  return (
    <div className="window-controls" role="group" aria-label="窗口控制">
      <button title="最小化" aria-label="最小化" onClick={run(() => app.minimize())}>
        <Minus size={15} />
      </button>
      <button title={label} aria-label={label} onClick={run(() => app.toggleMaximize())}>
        {maximized ? <Copy size={13} /> : <Square size={12} />}
      </button>
      <button
        className="window-close"
        title="关闭窗口"
        aria-label="关闭窗口"
        onClick={run(() => app.close())}
      >
        <X size={16} />
      </button>
    </div>
  )
}

export function WindowBar({ search, toast }: Props) {
  return (
    <header className="window-bar" data-tauri-drag-region="">
      <button
        className="quick-search"
        aria-label="搜索任务与笔记"
        aria-keyshortcuts="Control+k"
        title="搜索任务与笔记  Ctrl+K"
        onClick={search}
      >
        <Search size={15} />
        <span>搜索任务或笔记</span>
        <kbd>Ctrl K</kbd>
      </button>
      {isTauri() && <WindowControls toast={toast} />}
    </header>
  )
}
