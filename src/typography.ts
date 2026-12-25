import { useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import { isTauri } from '@tauri-apps/api/core'
import { getCurrentWindow } from '@tauri-apps/api/window'

export const themes = [
  { value: 'mist', label: '雾蓝' },
  { value: 'graphite', label: '深色石墨' },
] as const
export const chineseFonts = [
  { value: 'rounded', label: '霞鹜 975 圆体' },
  { value: 'sans', label: 'Noto Sans SC' },
  { value: 'classic', label: '经典宋体', hint: '正文使用黑体' },
  { value: 'yahei', label: '微软雅黑' },
  { value: 'system', label: '系统默认' },
] as const
export const westernFonts = [
  { value: 'nunito', label: 'Nunito' },
  { value: 'geist', label: 'Geist' },
  { value: 'segoe', label: 'Segoe UI' },
  { value: 'arial', label: 'Arial' },
  { value: 'system', label: '系统默认' },
] as const
export type Appearance = {
  theme: (typeof themes)[number]['value']
  typeface: (typeof chineseFonts)[number]['value']
  latin: (typeof westernFonts)[number]['value']
  size: number
}
export const defaults: Appearance = { theme: 'mist', typeface: 'rounded', latin: 'nunito', size: 14 }
const storageKey = 'reelink.appearance'
export const smallest = 12,
  largest = 18
function readAppearance(): Appearance {
  try {
    const raw = localStorage.getItem(storageKey)
    const data = raw ? JSON.parse(raw) : { typeface: localStorage.getItem('reelink.typeface') }
    return {
      theme: themes.find((item) => item.value === data.theme)?.value ?? defaults.theme,
      typeface: chineseFonts.find((item) => item.value === data.typeface)?.value ?? defaults.typeface,
      latin:
        westernFonts.find((item) => item.value === data.latin)?.value ??
        (data.typeface === 'classic' ? 'geist' : defaults.latin),
      size:
        Number.isInteger(data.size) && data.size >= smallest && data.size <= largest
          ? data.size
          : defaults.size,
    }
  } catch {
    return defaults
  }
}
let active = defaults
const themeListeners = new Set<() => void>()
function subscribeTheme(listener: () => void) {
  themeListeners.add(listener)
  return () => themeListeners.delete(listener)
}
export function useTheme() {
  return useSyncExternalStore(subscribeTheme, () => active.theme)
}
export function activeAppearance() {
  return active
}
async function syncWindow(theme: Appearance['theme'], icon: string) {
  const window = getCurrentWindow()
  await window.setTheme(theme === 'graphite' ? 'dark' : 'light').catch(() => {})
  const response = await fetch(icon)
  if (!response.ok) return
  const bytes = await response.arrayBuffer()
  // A newer selection may have been previewed or cancelled while reading the icon.
  if (active.theme === theme) await window.setIcon(new Uint8Array(bytes))
}
function apply(appearance: Appearance) {
  const root = document.documentElement
  const differentTheme = root.dataset.theme !== appearance.theme
  active = appearance
  root.dataset.theme = appearance.theme
  root.dataset.typeface = appearance.typeface
  root.dataset.latin = appearance.latin
  root.dataset.fontSize = String(appearance.size)
  root.style.fontSize = String((16 * appearance.size) / 14) + 'px'
  if (differentTheme) {
    themeListeners.forEach((listener) => listener())
    const icon = appearance.theme === 'graphite' ? './brand/graphite.png' : './brand/mist.png'
    document.querySelector('link[rel="icon"]')?.setAttribute('href', icon)
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', appearance.theme === 'graphite' ? '#0b0c0e' : '#ffffff')
    // A native decoration failure must not affect the preview or saved preference.
    if (isTauri()) void syncWindow(appearance.theme, icon).catch(() => {})
  }
}
export function restoreAppearance() {
  apply(readAppearance())
}

function persist(value: Appearance) {
  try {
    localStorage.setItem(storageKey, JSON.stringify(value))
  } catch {
    throw new Error('无法保存外观，请检查本机存储空间和写入权限。')
  }
}

export function toggleTheme() {
  const next: Appearance = { ...active, theme: active.theme === 'mist' ? 'graphite' : 'mist' }
  persist(next)
  apply(next)
}

// Preview stays local. Cancel, Esc and abandoning the dialog restore the saved values.
export function useAppearancePreview() {
  const original = useRef(activeAppearance())
  const [draft, set] = useState(original.current)
  useLayoutEffect(() => {
    apply(draft)
  }, [draft])
  useLayoutEffect(() => () => apply(original.current), [])
  function preview(patch: Partial<Appearance>) {
    set((value) => ({ ...value, ...patch }))
  }
  function commit() {
    if (draft === original.current) return
    persist(draft)
    original.current = draft
  }
  return { draft, preview, commit }
}
