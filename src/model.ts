export type Site = 'youtube' | 'bilibili' | 'douyin' | 'x' | 'web' | 'local' | 'saved'
export type Format = 'mp4' | 'mp3' | 'cover' | 'srt'
export type Status = 'queued' | 'running' | 'paused' | 'failed' | 'completed' | 'cancelled'
export type Operation = 'retry' | 'remove' | 'pause' | 'resume' | 'cancel'
export type Page = 'download' | 'convert' | 'history' | 'summary' | 'library'
export type Translation = { model: string; language: string; bilingual: boolean }
export type Settings = {
  directory: string
  concurrency: number
  clipboard: boolean
  quality: string
  format: Format
  cover: boolean
  subtitles: boolean
}
export type Clip = {
  url: string
  platform: Site
  title: string
  author: string
  thumbnail: string
  duration: number
  qualities?: number[]
  index?: number
  videoId?: string
  watermark?: 'unmarked' | 'unknown'
  truncated?: boolean
  filesize?: number
  availableFormats?: Format[]
  resolution?: string
}
export type Task = Clip &
  Omit<Settings, 'concurrency' | 'clipboard'> & {
    id: string
    status: Status
    progress: number
    eta: number | null
    speed: number
    downloaded: number
    total: number
    stage: string
    error: string
    path: string
    createdAt: number
    updatedAt: number
    warning?: string
    extras?: string[]
    actualQuality?: number
    translation?: Translation
  }
export type Versions = {
  current: string
  bundled: string
  external: boolean
  ejs: string
  warning?: string
  latest?: string
  available?: boolean
}
export type Snapshot = {
  items: Task[]
  settings: Settings
  engine: string
  versions: Versions
  ai?: import('./ai').AI
}
export const displayUrl = (text: string) => (/^https?:/i.test(text) ? text.split(/[?#]/)[0] : text)
export const defaults: Settings = {
  directory: '',
  concurrency: 2,
  clipboard: false,
  quality: 'best',
  format: 'mp4',
  cover: false,
  subtitles: false,
}
export const names = {
  youtube: 'YouTube',
  x: 'X',
  douyin: '抖音',
  bilibili: '哔哩哔哩',
  web: '其他网站',
  local: '本地文件',
  saved: '找回的下载',
}
export const sites = ['youtube', 'x', 'douyin', 'bilibili'] as const
export const states: Record<Status, string> = {
  running: '进行中',
  queued: '排队中',
  paused: '已暂停',
  failed: '失败',
  completed: '已完成',
  cancelled: '已取消',
}
export const formats: Record<Format, string> = {
  mp4: 'MP4 视频',
  mp3: 'MP3 音频',
  cover: '封面图片',
  srt: 'SRT 字幕',
}
export const qualityLabels: Record<string, string> = {
  best: '最高画质',
  '2160': '4K · 2160p',
  '1440': '2K · 1440p',
  '1080': '1080p',
  '720': '720p',
  '480': '480p',
  '360': '360p',
}
export const qualities = ['best', '2160', '1440', '1080', '720', '480', '360']
export const extensions =
  'mp4 m4v mov mkv webm avi flv ts mts m2ts mpg mpeg wmv 3gp gif mp3 m4a aac wav flac ogg oga opus wma srt vtt ass ssa'.split(
    ' ',
  )
export const languages: Record<string, string> = {
  'zh-Hans': '简体中文',
  'zh-Hant': '繁体中文',
  en: '英语',
  ja: '日语',
  ko: '韩语',
  fr: '法语',
  de: '德语',
  es: '西班牙语',
}
export const terminal = (s: Status) => ['completed', 'failed', 'cancelled'].includes(s)
export const active = (s: Status) => s === 'running' || s === 'queued'
export const basename = (path: string) => path.split(/[\\/]/).at(-1) || path
export const message = (e: unknown) => (e instanceof Error ? e.message : String(e))
export function duration(s?: number | null) {
  if (s == null || s < 0 || !Number.isFinite(s)) return ''
  const sec = Math.floor(s)
  const h = Math.floor(sec / 3600)
  const pad = (v: number) => String(v).padStart(2, '0')
  return (h ? h + ':' : '') + pad(Math.floor((sec / 60) % 60)) + ':' + pad(sec % 60)
}
export function size(v?: number) {
  if (!v || v <= 0 || !Number.isFinite(v)) return '0 B'
  const power = Math.min(4, Math.max(0, Math.floor(Math.log(v) / Math.log(1024))))
  return (v / 1024 ** power).toFixed(power > 1 ? 1 : 0) + ' ' + ['B', 'KB', 'MB', 'GB', 'TB'][power]
}
export function date(t: number) {
  const d = new Date(t * 1000)
  return (
    d.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit', year: 'numeric' }) +
    ' ' +
    d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })
  )
}
export const clipKey = (clip: Clip) => JSON.stringify([clip.url, clip.index ?? 0])
export function matchTasks(items: Task[], term: string, platform: Site | 'all', status: Status | 'all') {
  const query = term.toLocaleLowerCase().trim()
  return items.filter(
    (t) =>
      (platform === 'all' || t.platform === platform) &&
      (status === 'all' || t.status === status) &&
      (!query ||
        [t.title, t.author, t.url, t.path, names[t.platform]].some((s) =>
          s?.toLocaleLowerCase().includes(query),
        )),
  )
}
export function useFormats(clips: Clip[], local: boolean): Format[] {
  return (Object.keys(formats) as Format[]).filter(
    (f) => !local || clips.every((c) => !c.availableFormats || c.availableFormats.includes(f)),
  )
}
export function choices(clip: Clip, settings: Settings, translation?: Translation) {
  const media = ['mp3', 'mp4'].includes(settings.format)
  const local = clip.platform === 'local'
  return {
    ...clip,
    format: settings.format,
    quality: !local && settings.format === 'mp4' ? settings.quality : 'best',
    directory: settings.directory,
    subtitles: !local && media && settings.subtitles,
    cover: !local && media && settings.cover,
    ...(translation && settings.format === 'srt' ? { translation } : {}),
  }
}
