import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from 'react'
import { Check, ImagePlus, Moon, PanelLeft, PanelRight, Sun, Trash2 } from 'lucide-react'
import { Switch } from './control'
import { usePreference } from './hooks'
import { useTheme, type Appearance } from './typography'

type Glass = { blur: number; transparency: number }
// Keep the original blur and transparency fields readable by older clients.
type Optics = Glass & { workspace: Glass; cardTransparency: number }
const glassKey = 'reelink.wallpaperGlass'
const defaultCardTransparency = 16
function validLevel(value: number, max = 100) {
  return Number.isInteger(value) && value >= 0 && value <= max
}
function validGlass(value?: Glass): value is Glass {
  return !!value && validLevel(value.blur, 64) && validLevel(value.transparency)
}
function readGlass(): Record<string, Optics> {
  const result: Record<string, Optics> = {}
  let saved: Record<string, Optics>
  try {
    saved = JSON.parse(localStorage.getItem(glassKey) || '{}') ?? {}
  } catch {
    return result
  }
  for (const [key, entry] of Object.entries(saved)) {
    if (!/^(mist|graphite)\.(clear|frosted)$/.test(key) || !validGlass(entry)) continue
    const { blur, transparency, workspace, cardTransparency } = entry
    result[key] = {
      blur,
      transparency,
      workspace: validGlass(workspace) ? workspace : { blur, transparency },
      cardTransparency: validLevel(cardTransparency) ? cardTransparency : defaultCardTransparency,
    }
  }
  return result
}

function glassStyle(value: Glass) {
  return {
    '--wall-blur': value.blur + 'px',
    '--wall-alpha': (100 - value.transparency) / 100,
  }
}

const builtIn = [
  { id: 'forest', name: '雾林', src: './wallpapers/forest.webp' },
  { id: 'lake', name: '山湖', src: './wallpapers/lake.webp' },
  { id: 'stars', name: '星夜', src: './wallpapers/stars.webp' },
]

// Keep a single local copy outside the small string preference store.
// undefined reads it, null removes it. Only persist a new image on Save.
function customImage(image?: Blob | null) {
  return new Promise<Blob | undefined>((resolve, reject) => {
    const request = indexedDB.open('reelink.wallpapers', 1)
    request.onupgradeneeded = () => request.result.createObjectStore('images')
    request.onerror = () => reject(request.error)
    request.onsuccess = () => {
      const db = request.result
      const tx = db.transaction('images', image === undefined ? 'readonly' : 'readwrite')
      const store = tx.objectStore('images')
      const read = image === undefined ? store.get('custom') : undefined
      if (image === null) store.delete('custom')
      else if (image) store.put(image, 'custom')
      tx.oncomplete = () => resolve(read ? read.result : (image ?? undefined))
      tx.onabort = () => reject(tx.error)
      db.close()
    }
  })
}

async function prepareImage(file: File) {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    throw new Error('请选择 JPG、PNG 或 WebP 图片。')
  }
  if (file.size > 32 * 1024 * 1024) throw new Error('图片超过 32 MB，请选择较小的图片。')
  const image = await createImageBitmap(file)
  try {
    const scale = Math.min(1, 2560 / Math.max(image.width, image.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.width * scale))
    canvas.height = Math.max(1, Math.round(image.height * scale))
    const context = canvas.getContext('2d')
    if (!context) throw new Error('无法处理图片，请重试。')
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject()), 'image/webp', 0.9),
    )
  } finally {
    image.close()
  }
}

type Wallpaper = {
  id: string
  full: boolean
  glass: Record<string, Optics>
  custom?: Blob | null
}

function readWallpaper(): Wallpaper {
  try {
    return {
      id: localStorage.getItem('reelink.wallpaper') || 'forest',
      full: localStorage.getItem('reelink.wallpaperFull') === '1',
      glass: readGlass(),
    }
  } catch {
    return { id: 'forest', full: false, glass: {} }
  }
}

function useWallpaperState() {
  const [saved, setSaved] = useState(readWallpaper)
  const [draft, setDraft] = useState<Partial<Wallpaper>>()
  const [mode, changeMode] = usePreference('reelink.clearGlass', '0')
  const clear = mode === '1'
  const theme = useTheme()
  const dark = theme === 'graphite'
  const { id, full, custom, glass } = { ...saved, ...draft }
  const [src, setSrc] = useState('')
  useEffect(() => {
    let active = true
    void customImage()
      .then((blob) => {
        if (active && blob) setSaved((prev) => (prev.custom === undefined ? { ...prev, custom: blob } : prev))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])
  useLayoutEffect(() => {
    if (!custom) {
      setSrc('')
      return
    }
    const url = URL.createObjectURL(custom)
    setSrc(url)
    return () => URL.revokeObjectURL(url)
  }, [custom])

  const choices = src ? [...builtIn, { id: 'custom', name: '自定义', src }] : builtIn
  const current = choices.find((item) => item.id === id) ?? builtIn[0]
  const key = theme + (clear ? '.clear' : '.frosted')
  const workspace = { blur: clear ? 1 : 6, transparency: clear ? 75 : 55 }
  const sidebar =
    current.id === 'custom' || full
      ? workspace
      : { blur: clear ? 14 : 56, transparency: clear ? (dark ? 56 : 45) : dark ? 49 : 25 }
  const optics = glass[key] ?? { ...sidebar, workspace, cardTransparency: defaultCardTransparency }
  // A URL in a custom property is resolved relative to the consuming CSS file.
  const image = { backgroundImage: 'url("' + new URL(current.src, document.baseURI).href + '")' }
  const sidebarStyle = {
    ...(!full && image),
    '--wall-image': full ? image.backgroundImage : undefined,
    ...glassStyle(optics),
  }
  const workspaceStyle = full
    ? ({
        ...glassStyle(optics.workspace),
        '--card-opacity': 100 - optics.cardTransparency + '%',
      } as CSSProperties)
    : undefined

  function preview(patch: Partial<Wallpaper>) {
    setDraft((prev) => ({ ...prev, ...patch }))
  }
  function adjust(patch?: Partial<Optics>) {
    const next = { ...glass }
    if (patch) next[key] = { ...optics, ...patch }
    else if (full) delete next[key]
    else next[key] = { ...optics, ...sidebar }
    preview({ glass: next })
  }
  const discard = useCallback(() => setDraft(undefined), [])
  async function commit() {
    if (!draft) return
    const fields = [
      ['reelink.wallpaper', id],
      ['reelink.wallpaperFull', full ? '1' : '0'],
      [glassKey, JSON.stringify(glass)],
    ]
    const previous = new Map<string, string | null>()
    try {
      for (const [name, value] of fields) {
        const prior = localStorage.getItem(name)
        if (prior === value) continue
        localStorage.setItem(name, value)
        previous.set(name, prior)
      }
      if (draft.custom !== undefined) await customImage(draft.custom)
    } catch {
      for (const [name, value] of previous) {
        if (value === null) localStorage.removeItem(name)
        else localStorage.setItem(name, value)
      }
      throw new Error('无法保存壁纸，请检查本机存储空间和写入权限。')
    }
    setSaved((prev) => ({ ...prev, ...draft }))
    discard()
  }
  return {
    current,
    choices,
    full,
    clear,
    dark,
    image,
    sidebarStyle,
    workspaceStyle,
    optics,
    preview,
    adjust,
    commit,
    discard,
    hasCustom: !!src,
    setClear: (on: boolean) => changeMode(on ? '1' : '0'),
  }
}

const WallpaperContext = createContext<ReturnType<typeof useWallpaperState> | null>(null)
export function useWallpaper() {
  const state = useContext(WallpaperContext)
  if (!state) throw new Error('Missing WallpaperProvider')
  return state
}

// Share one fixed image across both panes. Slider updates only rerender the
// settings and navigation, never the download queue or the active reader.
export function WallpaperProvider({ children }: { children: ReactNode }) {
  const state = useWallpaperState()
  return (
    <WallpaperContext.Provider value={state}>
      {state.full && <div className="wall-canvas" aria-hidden="true" style={state.image} />}
      {children}
    </WallpaperContext.Provider>
  )
}

export function WorkspaceMain({ children }: { children: ReactNode }) {
  const { clear, workspaceStyle } = useWallpaper()
  return (
    <main id="top" tabIndex={-1} data-clear={clear} style={workspaceStyle}>
      {children}
    </main>
  )
}

function WallSlider({
  label,
  area = '',
  value,
  change,
  pixels = false,
}: {
  label: string
  area?: string
  value: number
  change: (value: number) => void
  pixels?: boolean
}) {
  const max = pixels ? 64 : 100
  return (
    <label>
      {label}
      <input
        type="range"
        min="0"
        max={max}
        value={value}
        style={{ backgroundSize: (value / max) * 100 + '% 100%' }}
        aria-label={area + label}
        aria-valuetext={value + (pixels ? ' 像素' : '%')}
        onChange={(e) => change(e.target.valueAsNumber)}
      />
      <span>
        {value}
        {pixels ? ' px' : '%'}
      </span>
    </label>
  )
}

function GlassSliders({
  area,
  value,
  change,
}: {
  area: '' | '左侧导航' | '右侧工作区'
  value: Glass
  change: (value: Glass) => void
}) {
  return (
    <div className="wall-zone" role="group" aria-label={area || '左侧导航'}>
      {area && (
        <strong>
          {area === '左侧导航' ? <PanelLeft size={15} /> : <PanelRight size={15} />}
          {area}
        </strong>
      )}
      <WallSlider
        label="模糊度"
        area={area}
        pixels
        value={value.blur}
        change={(blur) => change({ blur, transparency: value.transparency })}
      />
      <WallSlider
        label="透明度"
        area={area}
        value={value.transparency}
        change={(transparency) => change({ transparency, blur: value.blur })}
      />
    </div>
  )
}

export function WallpaperPanel({
  theme,
  busy,
  processing,
}: {
  theme: (patch: Partial<Appearance>) => void
  busy: boolean
  processing: (busy: boolean) => void
}) {
  const walls = useWallpaper()
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState('')
  async function change(file: File | null) {
    setError('')
    processing(true)
    try {
      const custom = file && (await prepareImage(file))
      if (!input.current) return
      walls.preview({
        custom,
        id: custom ? 'custom' : walls.current.id === 'custom' ? 'forest' : walls.current.id,
      })
    } catch (e) {
      setError(
        e instanceof Error && !(e instanceof DOMException) ? e.message : '无法读取图片，请换一张图片。',
      )
    } finally {
      processing(false)
    }
  }
  return (
    <div className="wall-panel settings-scroll">
      <div className="setting-line wall-scope">
        <div>
          <strong>全屏壁纸</strong>
          <p>开启后，壁纸会从侧栏延伸到右侧工作区。</p>
        </div>
        <Switch label="全屏壁纸" on={walls.full} set={(full) => walls.preview({ full })} />
      </div>
      <div className="wall-grid">
        {walls.choices.map((wall) => (
          <button
            key={wall.id}
            disabled={busy}
            aria-pressed={wall.id === walls.current.id}
            onClick={() => {
              walls.preview({ id: wall.id })
              setError('')
            }}
          >
            <img src={wall.src} alt="" />
            <span>{wall.name}</span>
            {wall.id === walls.current.id && <Check size={17} />}
          </button>
        ))}
        {!walls.hasCustom && (
          <button
            className="wall-upload"
            aria-label="添加自定义壁纸"
            disabled={busy}
            onClick={() => input.current?.click()}
          >
            <ImagePlus size={23} />
            自定义
          </button>
        )}
      </div>
      <input
        ref={input}
        type="file"
        hidden
        accept="image/jpeg,image/png,image/webp"
        aria-label="选择壁纸图片"
        onChange={(event) => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (file) void change(file)
        }}
      />
      <div className="wall-actions">
        <p className="wall-hint" role="status">
          {busy
            ? '正在处理图片…'
            : walls.hasCustom
              ? '自定义图片仅保存在本机'
              : '支持 JPG、PNG、WebP，最大 32 MB。图片仅保存在本机。'}
        </p>
        {walls.hasCustom && (
          <>
            <button className="text-button" disabled={busy} onClick={() => input.current?.click()}>
              <ImagePlus size={16} />
              更换图片
            </button>
            <button
              className="text-button"
              aria-label="移除自定义壁纸"
              title="移除自定义壁纸"
              disabled={busy}
              onClick={() => void change(null)}
            >
              <Trash2 size={16} />
              移除
            </button>
          </>
        )}
      </div>
      {error && (
        <p className="error-line" role="alert">
          {error}
        </p>
      )}
      <div className="wall-optics">
        <div className="wall-actions">
          <strong>{walls.clear ? '清透玻璃' : '磨砂玻璃'}</strong>
          <div className="view-switch" role="group" aria-label="壁纸预览主题">
            <button aria-pressed={!walls.dark} onClick={() => theme({ theme: 'mist' })}>
              <Sun size={15} />
              雾蓝
            </button>
            <button aria-pressed={walls.dark} onClick={() => theme({ theme: 'graphite' })}>
              <Moon size={15} />
              深色石墨
            </button>
          </div>
        </div>
        <div className="wall-zones">
          <GlassSliders area={walls.full ? '左侧导航' : ''} value={walls.optics} change={walls.adjust} />
          {walls.full && (
            <GlassSliders
              area="右侧工作区"
              value={walls.optics.workspace}
              change={(workspace) => walls.adjust({ workspace })}
            />
          )}
        </div>
        {walls.full && (
          <div className="wall-cards">
            <WallSlider
              label="右侧卡片透明度"
              value={walls.optics.cardTransparency}
              change={(cardTransparency) => walls.adjust({ cardTransparency })}
            />
          </div>
        )}
      </div>
      <p className="wall-hint">拖动即可预览。点击「保存设置」后，参数按主题和玻璃模式分别保留。</p>
    </div>
  )
}
