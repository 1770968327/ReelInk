import type { Site, Status, Task } from './model'
import { basename } from './model'

export type Profile = {
  id: string
  name: string
  kind: 'chat' | 'responses' | 'codex'
  baseUrl: string
  model: string
  cliPath: string
  hasKey: boolean
}
export type Draft = Profile & { apiKey: string; clearKey: boolean }
export const styles = { notes: '详细笔记', brief: '快速摘要', study: '学习提纲', meeting: '会议纪要' }
export const modes = { auto: '字幕优先', subtitle: '仅使用字幕', speech: '转写语音', visual: '仅分析画面' }
export const languages = {
  'zh-Hans': '简体中文',
  'zh-Hant': '繁体中文',
  en: '英语',
  ja: '日语',
  original: '保持原语言',
}
export const sources = { subtitle: '字幕', speech: '语音转写', text: '文本', visual: '画面识别' }
export const localSpeech = 'local-whisper'
export type Options = {
  profile: string
  mode: keyof typeof modes
  vision: boolean
  language: keyof typeof languages
  style: keyof typeof styles
}
export type Prefs = Options & {
  speechProfile: string
  speechModel: string
  visionProfile: string
  visionModel: string
  auto: boolean
}
export type Job = Options & {
  id: string
  taskId: string
  title: string
  sourceTitle: string
  source?: keyof typeof sources
  platform: Site
  provider: string
  model: string
  status: Status | 'waiting'
  stage: string
  failedAt?: string
  localSpeech?: boolean
  progress: number
  duration: number
  playable: boolean
  favorite: boolean
  createdAt: number
  updatedAt: number
  error: string
  warning: string
  tags: string[]
  snippet: string
}
export type Citation = { id: string; start: number }
export type Reply = { answer: string; citations: Citation[] }
export type Chat = { role: 'user' | 'assistant'; content: string; citations?: Citation[] }
export type Note = Job & {
  sourceUrl: string
  timing: 'exact' | 'chunk' | 'none'
  summary: string
  points: string[]
  chapters: { start: number; title: string; body: string }[]
  actions: string[]
  mindmap: { title: string; children: string[] }[]
  segments: { start: number; end: number; text: string }[]
  frames: { start: number; file: string; caption: string }[]
  memo: string
  chat: Chat[]
}
export type Material = { taskId?: string; path?: string; subtitle?: string; title: string }
export type AI = { jobs: Job[]; profiles: Profile[]; settings: Prefs; localSpeechAvailable?: boolean }
export type AIProps = {
  ai: AI
  toast: (s: string) => void
  refresh: () => Promise<void>
  settings: () => void
  openNote: (id: string, time?: number) => void
}
export type Enqueued = { added: string[]; duplicates: string[] }
export const initialAI: AI = {
  profiles: [],
  jobs: [],
  settings: {
    profile: '',
    speechProfile: '',
    speechModel: 'whisper-1',
    visionProfile: '',
    visionModel: '',
    auto: false,
    mode: 'auto',
    vision: false,
    language: 'zh-Hans',
    style: 'notes',
  },
}
export function entries<T extends string>(values: Record<T, string>) {
  return (Object.keys(values) as T[]).map((value) => ({ value, label: values[value] }))
}
export function optionsFor(prefs: Prefs): Options {
  const { profile, mode, vision, language, style } = prefs
  return { profile, mode, vision, language, style }
}
export const pending = (job: Job) => ['running', 'waiting', 'queued'].includes(job.status)
export const asFile = (path: string): Material => ({ path, title: basename(path) })
export const asTask = (t: Task): Material => ({ taskId: t.id, title: t.title })
export const sourceKey = (item: Material) => item.taskId || item.path?.toLowerCase() || ''
export const mergeSources = (a: Material[], b: Material[]) => [
  ...new Map([...b, ...a].map((s) => [sourceKey(s), s])).values(),
]
export const optionsLabel = (p: Profile) => ({
  value: p.id,
  label: p.name + ' · ' + (p.model || 'CLI 默认模型'),
})
export const modelChoices = (ai: AI) => ai.profiles.map(optionsLabel)
export const describe = (opts: Options, config: Prefs) => {
  const types: string[] = []
  if (['subtitle', 'auto'].includes(opts.mode)) types.push('字幕或文本')
  if (opts.mode === 'speech' || (opts.mode === 'auto' && config.speechProfile)) {
    const material = config.speechProfile === localSpeech ? '本机转写的文字' : '音频'
    types.push((opts.mode === 'auto' ? '无字幕时的' : '') + material)
  }
  if (opts.vision || opts.mode === 'visual') types.push('关键画面')
  return types.join('、')
}
