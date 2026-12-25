import type { Clip, Format, Status } from '../../src/model'

export type Choices = {
  format: Format
  quality: string
  subtitles: boolean
  cover: boolean
  playlist: boolean
  theme: 'mist' | 'graphite'
  font: number
}
export type MediaFile = { name: string; size: number; type: string; location: string }
export type Item = Clip &
  Choices & {
    kind: 'download' | 'convert' | 'summary' | 'model' | 'push' | 'pull'
    remote?: boolean
    target?: string
    attachment?: number
    attachments?: Array<{ index: number; format: 'cover' | 'srt' }>
    receipt?: string
    noteId?: string
    model?: string
    id: string
    createdAt: number
    updatedAt: number
    status: Status
    progress: number
    downloaded: number
    total: number
    speed: number
    stage: string
    warning?: string
    error?: string
    actualQuality?: number
    files?: MediaFile[]
  }
export type Snapshot = {
  items: Item[]
  settings: Partial<Choices>
  build: { version: string; arch: string; engine: string }
  cookies: boolean
  localReady?: boolean
}
export const defaults: Choices = {
  format: 'mp4',
  quality: 'best',
  subtitles: false,
  cover: false,
  playlist: false,
  theme: 'mist',
  font: 100,
}
export const empty: Snapshot = {
  items: [],
  settings: {},
  build: { version: '', arch: '', engine: '' },
  cookies: false,
}
export const active = (t: Item) => t.status === 'running' || t.status === 'queued'
export const complete = (t: Item) => t.status === 'completed'
export const describeError = (error: unknown) => (error instanceof Error ? error.message : String(error))
type Response = { id: string; event?: string; data?: unknown; error?: string }
declare global {
  interface Window {
    ReelInk?: { post: (text: string) => void }
    pcBack?: () => boolean
    inkBack?: () => boolean
    inkDismiss?: () => void
    inkMessage?: (message: Response) => void
  }
}

// On one- and two-core devices, leave rendering time for the media worker.
if (navigator.hardwareConcurrency <= 2) document.documentElement.classList.add('low-power')

let counter = 0
const pending = new Map<string, { resolve: (value: unknown) => void; reject: (e: Error) => void }>()
window.inkMessage = (msg) => {
  if (msg.event) {
    window.dispatchEvent(new CustomEvent('ink.' + msg.event, { detail: msg.data }))
    return
  }
  const cb = pending.get(msg.id)
  if (!cb) return
  pending.delete(msg.id)
  if (msg.error) cb.reject(new Error(msg.error))
  else cb.resolve(msg.data)
}

export function call<T = unknown>(action: string, data: object = {}): Promise<T> {
  return new Promise((resolve, reject) => {
    if (!window.ReelInk) return reject(new Error('请在影墨 Android 应用内使用。'))
    const id = String(++counter)
    const raw = JSON.stringify({ id, action, data })
    if (raw.length > 1900000) return reject(new Error('内容过长，请分批处理。'))
    pending.set(id, { resolve: (value) => resolve(value as T), reject })
    try {
      window.ReelInk.post(raw)
    } catch (e) {
      pending.delete(id)
      reject(e)
    }
  })
}

export async function inspectMany(
  text: string,
  playlist: boolean,
  run: { key: string; stopped: boolean },
  progress: (value: string) => void,
  prefix = '',
) {
  const key = run.key
  // A single simple URL is normalized and checked by inspect_url itself.
  // Keep share text, short codes, punctuation and batches on the full tokenizer.
  const single = text.trim()
  const direct =
    !prefix &&
    single.length <= 8192 &&
    /^https?:\/\/[a-z0-9.-]+\/[a-z0-9_./?=%&+~#-]*[a-z0-9_/#=-]$/i.test(single)
  const links = direct ? [single] : await call<string[]>(prefix + 'links', { text, key })
  const clips: Clip[] = []
  const warnings: string[] = []
  for (let i = 0; i < links.length && !run.stopped; i++) {
    progress('正在解析 ' + (i + 1) + ' / ' + links.length)
    try {
      const next = await call<Clip[]>(prefix + 'inspect', { url: links[i], playlist, key })
      clips.push(...next)
      if (next.some((c) => c.truncated)) warnings.push('此合集较长，仅显示首批内容。')
    } catch (e) {
      warnings.push((links.length > 1 ? '第 ' + (i + 1) + ' 条 · ' : '') + describeError(e))
    }
    if (clips.length >= 200) {
      warnings.push('预览最多显示 200 项。')
      break
    }
  }
  if (!clips.length) throw new Error(warnings.join('\n') || '没有找到可用的视频。')
  return { clips: clips.slice(0, 200), warnings }
}
