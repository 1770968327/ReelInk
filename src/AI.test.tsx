// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { defaults, type Snapshot, type Task } from './model'
import { initialAI, optionsFor, type AI, type Profile, type Note } from './ai'
import * as api from './api'
import App from './App'
vi.mock('./api', () => ({
  desktop: true,
  call: vi.fn(),
  chooseMaterials: vi.fn(),
  chooseSubtitle: vi.fn(),
  chooseFolder: vi.fn(),
  clipboardText: vi.fn(),
  copyText: vi.fn(),
  fileDrop: () => () => {},
}))
const call = vi.mocked(api.call)
const conn: Profile = {
  id: 'p',
  name: '本机测试',
  kind: 'chat',
  baseUrl: 'http://127.0.0.1:1234/v1',
  model: 'local',
  hasKey: false,
  cliPath: '',
}
const config = { ...initialAI.settings, profile: 'p' }
const note: Note = {
  ...optionsFor(config),
  id: 'n',
  taskId: 't',
  provider: '本机测试',
  model: 'local',
  progress: 100,
  title: '拍摄笔记',
  sourceTitle: '摄影讲解',
  source: 'subtitle',
  status: 'completed',
  stage: '已生成笔记',
  error: '',
  platform: 'web',
  duration: 64,
  createdAt: 1,
  updatedAt: 1,
  warning: '',
  favorite: false,
  tags: ['摄影'],
  snippet: '观察光源',
  sourceUrl: '',
  timing: 'exact',
  summary: '观察光源',
  points: ['顺光'],
  actions: ['尝试曝光'],
  chapters: [{ title: '曝光', body: '照亮主体', start: 0 }],
  mindmap: [{ title: '首要事项', children: ['拍摄位置'] }],
  segments: [
    { start: 0, end: 1, text: '先看看阳光' },
    { start: 3, end: 4, text: '再看看云' },
  ],
  frames: [],
  memo: '个人想法',
  chat: [],
  playable: false,
}
const task = {
  ...defaults,
  id: 't',
  url: 'https://example.org/watch?v=1&sig=secret',
  title: '摄影讲解',
  author: '作者',
  duration: 64,
  platform: 'web',
  thumbnail: '',
  status: 'completed',
  path: 'C:/video.mp4',
  createdAt: 1,
  updatedAt: 1,
  total: 865400,
  progress: 100,
  eta: 0,
  speed: 0,
  downloaded: 865400,
  stage: '完成',
  error: '',
} as Task
let store: Snapshot & { ai: AI }
const byButton = (name: string) => screen.getByRole('button', { name })
const mount = () => {
  const user = userEvent.setup()
  render(<App />)
  return user
}
beforeAll(() => {
  window.scrollTo = vi.fn()
  HTMLElement.prototype.scrollIntoView = vi.fn()
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
})
beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  store = {
    engine: 'v',
    settings: defaults,
    items: [task],
    versions: { current: 'v', bundled: 'v', ejs: 'e', external: false },
    ai: { settings: { ...config }, jobs: [], profiles: [{ ...conn }] },
  }
  call.mockImplementation(async (method, raw) => {
    const p = raw as { id: string; profile: Profile; title: string; memo: string }
    if (method === 'state') return structuredClone(store)
    if (method === 'ai.note') return structuredClone(note)
    if (method === 'ai.ask') return { answer: '视频提到了阳光。', citations: [{ id: 'n', start: 0 }] }
    if (method === 'ai.images') return {}
    if (method === 'ai.search') return ['n']
    if (method === 'ai.start') return { added: ['123'], duplicates: [] }
    if (method === 'ai.saveProfile') {
      const profile = { ...conn, kind: p.profile.kind }
      store.ai.profiles = [profile]
      store.ai.settings.profile = conn.id
      return profile
    }
    if (method === 'ai.edit') return null
    if (method === 'ai.export') return 'C:/files/笔记.pdf'
    if (method === 'ai.models') return ['test-model']
    if (method === 'ai.test') return '测试连接成功'
    if (method === 'links') return [task.url]
    if (method === 'inspect') return [task]
    if (method === 'add') return { added: ['1'], duplicates: [], analysis: { added: ['2'], duplicates: [] } }
    return null
  })
})
afterEach(cleanup)
describe('AI summary and general sites', () => {
  it('routes a completed note from quick view and Ctrl K to the full reader', async () => {
    store.ai.jobs = [note, { ...note, id: 'waiting', title: '未完成笔记', status: 'waiting' }]
    const user = mount()
    await screen.findByText(task.title)
    await user.click(byButton('知识库速览'))
    const preview = within(screen.getByRole('dialog', { name: '最近 AI 笔记' }))
    expect(preview.queryByText('未完成笔记')).toBeNull()
    await user.click(preview.getByText(note.title))
    expect(await screen.findByRole('heading', { name: note.title })).toBeTruthy()
    await user.keyboard('{Control>}k{/Control}')
    expect(document.activeElement).toBe(screen.getByRole('searchbox', { name: '搜索任务与笔记' }))
    await user.keyboard('观察光源{Enter}')
    await waitFor(() => expect(screen.queryByRole('searchbox')).toBeNull())
    expect(await screen.findByRole('button', { name: '返回知识库' })).toBeTruthy()
    await user.keyboard('{Control>}4{/Control}')
    expect(await screen.findByRole('button', { name: '网格视图' })).toBeTruthy()
    await user.keyboard('{Control>}k{/Control}')
    await user.keyboard('{Control>}l{/Control}')
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText('视频链接')))
  })

  it('keeps the selected grid layout and current chapter when entering and leaving focus mode', async () => {
    store.ai.jobs = [note]
    const user = mount()
    await user.click(byButton('知识库'))
    await user.click(await screen.findByRole('button', { name: '网格视图' }))
    await user.click(await screen.findByRole('button', { name: note.title }))
    await user.click(await screen.findByRole('button', { name: '章节' }))
    await user.click(byButton('专注阅读'))
    expect(screen.queryByRole('heading', { name: note.title })).toBeNull()
    expect(screen.getByText('照亮主体')).toBeTruthy()
    await user.click(byButton('显示视频和笔记信息'))
    expect(screen.getByRole('heading', { name: note.title })).toBeTruthy()
    expect(screen.getByText('照亮主体')).toBeTruthy()
    await user.click(byButton('返回知识库'))
    expect(await screen.findByRole('button', { name: '网格视图', pressed: true })).toBeTruthy()
    expect(call.mock.calls.some(([method]) => method === 'ai.start' || method === 'ai.ask')).toBe(false)
  })
  it('switches ASR to local without sending a test or losing the cloud text service', async () => {
    store.ai.localSpeechAvailable = true
    store.ai.settings.speechProfile = 'p'
    const user = mount()
    await user.click(byButton('AI 总结'))
    await user.click(byButton('AI 设置'))
    await user.click(byButton('模型分配'))
    await user.click(screen.getByRole('combobox', { name: '语音转写服务' }))
    await user.click(screen.getByRole('option', { name: '本机转写 · Whisper' }))
    expect(screen.queryByText('测试转写')).toBeNull()
    expect((screen.getByLabelText('转写模型') as HTMLInputElement).disabled).toBe(true)
    await user.click(byButton('保存分配'))
    expect(call).toHaveBeenCalledWith(
      'ai.configure',
      expect.objectContaining({ profile: 'p', speechProfile: 'local-whisper', speechModel: 'whisper-1' }),
    )
    expect(call).not.toHaveBeenCalledWith('ai.test', expect.anything())
  })

  it('tests the audio route only on an explicit click', async () => {
    store.ai.settings.speechProfile = 'p'
    const user = mount()
    await user.click(byButton('AI 总结'))
    await user.click(byButton('AI 设置'))
    await user.click(byButton('模型分配'))
    await user.click(byButton('检查模型'))
    expect(call).toHaveBeenCalledWith('ai.test', expect.objectContaining({ purpose: 'speech' }))
    expect(call).not.toHaveBeenCalledWith('ai.test', expect.objectContaining({ testAudio: true }))
    await user.click(byButton('测试转写'))
    expect(call).toHaveBeenCalledWith(
      'ai.test',
      expect.objectContaining({
        testAudio: true,
        purpose: 'speech',
        profile: expect.objectContaining({ model: 'whisper-1' }),
      }),
    )
  })

  it('offers a confirmed local retry for old 404s without changing other tasks', async () => {
    store.ai.localSpeechAvailable = true
    store.ai.jobs = [{ ...note, status: 'failed', error: '找不到 AI 模型或接口，请检查模型名称与地址前缀。' }]
    const user = mount()
    await user.click(byButton('AI 总结'))
    await user.click(byButton('改用本机转写'))
    expect(call).not.toHaveBeenCalledWith('ai.action', expect.anything())
    await user.click(byButton('转写并总结'))
    expect(call).toHaveBeenCalledWith('ai.action', { id: 'n', op: 'retryLocal' })
    expect(call).not.toHaveBeenCalledWith('ai.configure', expect.anything())
  })

  it('describes local speech as text transfer only', async () => {
    store.ai.localSpeechAvailable = true
    store.ai.settings.speechProfile = 'local-whisper'
    const user = mount()
    await user.click(byButton('AI 总结'))
    expect(await screen.findByText(/本机转写的文字/)).toBeTruthy()
    expect(screen.queryByText(/无字幕时的音频/)).toBeNull()
  })

  it('accepts public links for download and lets the user enable or decline AI', async () => {
    const user = mount()
    await user.type(screen.getByLabelText('视频链接'), task.url)
    await user.click(byButton('解析链接'))
    const toggle = await screen.findByRole('checkbox', { name: '下载后总结' })
    expect(toggle.getAttribute('aria-checked')).toBe('false')
    await user.click(toggle)
    expect(screen.getByText(/将尝试同时保存字幕/)).toBeTruthy()
    await user.click(byButton('开始下载'))
    expect(call).toHaveBeenCalledWith('add', {
      items: [expect.objectContaining({ platform: 'web', url: task.url })],
      summary: true,
    })
    expect(await screen.findByText(/可在 AI 总结页查看/)).toBeTruthy()
  })
  it('stages completed downloads for confirmation without auto-starting', async () => {
    const user = mount()
    await user.click(byButton('历史记录'))
    await user.click(await screen.findByRole('button', { name: 'AI 总结视频' }))
    expect(byButton('生成总结')).toBeTruthy()
    expect(call.mock.calls.some(([a]) => a === 'ai.start')).toBe(false)
    vi.mocked(api.chooseSubtitle).mockResolvedValue('D:/讲义.srt')
    await user.click(byButton('添加外挂字幕'))
    await user.click(byButton('生成总结'))
    expect(call).toHaveBeenCalledWith('ai.start', {
      sources: [{ taskId: 't', subtitle: 'D:/讲义.srt' }],
      options: optionsFor(config),
      force: false,
    })
  })
  it('stages local materials, selects a style and starts one batch', async () => {
    const user = mount()
    vi.mocked(api.chooseMaterials).mockResolvedValue(['D:/A.mp4', 'D:/a.mp4', 'D:/B.srt'])
    await user.click(byButton('AI 总结'))
    await user.click(byButton('选择素材'))
    await user.click(screen.getByRole('combobox', { name: '笔记类型' }))
    await user.click(screen.getByRole('option', { name: '学习提纲' }))
    await user.click(byButton('生成总结（2）'))
    expect(call).toHaveBeenCalledWith(
      'ai.start',
      expect.objectContaining({
        sources: [{ path: 'D:/a.mp4' }, { path: 'D:/B.srt' }],
        options: { ...optionsFor(config), style: 'study' },
      }),
    )
  })
  it('shows errors without clearing the chosen material', async () => {
    const user = mount()
    vi.mocked(api.chooseMaterials).mockResolvedValue(['D:/字幕.srt'])
    await user.click(byButton('AI 总结'))
    await user.click(byButton('选择素材'))
    call.mockRejectedValueOnce(new Error('本次请求被拒绝'))
    await user.click(byButton('生成总结'))
    expect((await screen.findByRole('alert')).textContent).toContain('本次请求被拒绝')
    expect(byButton('生成总结')).toBeTruthy()
  })
  it('keeps a staged link opt-in cancellable and passes through the selected options', async () => {
    vi.mocked(api.clipboardText).mockResolvedValue('')
    const user = mount()
    await user.click(byButton('AI 总结'))
    await user.click(screen.getByRole('combobox', { name: '输出语言' }))
    await user.click(screen.getByRole('option', { name: '英语' }))
    await user.click(byButton('粘贴视频链接'))
    await user.type(screen.getByLabelText('视频链接'), task.url)
    await user.click(byButton('解析链接'))
    const toggle = await screen.findByRole('checkbox', { name: '下载后总结' })
    expect(toggle.getAttribute('aria-checked')).toBe('true')
    await user.click(byButton('开始下载'))
    expect(call).toHaveBeenCalledWith(
      'add',
      expect.objectContaining({ summary: { ...optionsFor(config), language: 'en' } }),
    )
  })
  it('renders the note, transcript, chapters, diagram, edit and PDF actions', async () => {
    store.ai.jobs = [note]
    const user = mount()
    await user.click(byButton('历史记录'))
    await user.click(await screen.findByRole('button', { name: '查看 AI 笔记' }))
    expect(await screen.findByText('观察光源')).toBeTruthy()
    await user.click(byButton('章节'))
    expect(screen.getByText('照亮主体')).toBeTruthy()
    await user.click(byButton('原文'))
    await user.type(screen.getByLabelText('查找原文'), '阳光')
    expect(screen.queryByText('再看看云')).toBeNull()
    await user.click(byButton('思维导图'))
    expect(screen.getByText('拍摄位置')).toBeTruthy()
    await user.click(byButton('编辑笔记'))
    await user.type(screen.getByLabelText('个人笔记'), '已记录')
    await user.click(byButton('保存修改'))
    expect(call).toHaveBeenCalledWith('ai.edit', expect.objectContaining({ id: 'n', memo: '个人想法已记录' }))
    vi.mocked(api.chooseFolder).mockResolvedValue('C:/files')
    await user.click(byButton('导出笔记'))
    await user.click(screen.getByRole('combobox', { name: '导出格式' }))
    await user.click(screen.getByRole('option', { name: 'PDF 文档' }))
    await user.click(screen.getByRole('checkbox', { name: '附上完整原文' }))
    await user.click(byButton('选择文件夹'))
    expect(await screen.findByText('C:/files/笔记.pdf')).toBeTruthy()
    expect(call).toHaveBeenCalledWith('ai.export', {
      id: 'n',
      kind: 'pdf',
      directory: 'C:/files',
      transcript: true,
      typeface: 'rounded',
      theme: 'mist',
    })
  })
  it('uses selected notes only for Q&A and follows a citation to the transcript', async () => {
    store.ai.jobs = [note, { ...note, id: 'n2', title: '另一篇' }]
    const user = mount()
    await user.click(byButton('知识库'))
    await user.click(await screen.findByRole('button', { name: '跨笔记问答' }))
    await user.click(screen.getByRole('checkbox', { name: '选择 拍摄笔记' }))
    await user.click(screen.getByRole('checkbox', { name: '选择 另一篇' }))
    await user.click(byButton('提问（2/8）'))
    await user.type(screen.getByLabelText('输入问题'), '提到了什么')
    await user.click(byButton('发送'))
    expect(await screen.findByText('视频提到了阳光。')).toBeTruthy()
    expect(call).toHaveBeenCalledWith(
      'ai.ask',
      expect.objectContaining({ ids: ['n', 'n2'], profile: 'p', question: '提到了什么' }),
    )
    await user.click(screen.getByText(/笔记 1 · 00:00/))
    expect(await screen.findByText('先看看阳光')).toBeTruthy()
  })
  it('can configure a new connection, models and preferences explicitly', async () => {
    store.ai = structuredClone(initialAI)
    const user = mount()
    await user.click(byButton('AI 总结'))
    await user.click(byButton('设置 AI 服务'))
    const d = within(screen.getByRole('dialog'))
    const url = d.getByLabelText(/接口地址/)
    await user.clear(url)
    await user.type(url, 'http://127.0.0.1:8317/v1')
    await user.click(d.getByText('获取模型'))
    await user.click(d.getByRole('combobox', { name: '选择可用模型' }))
    await user.click(d.getByRole('option', { name: 'test-model' }))
    await user.click(d.getByText('测试连接'))
    expect(await d.findByText('测试连接成功')).toBeTruthy()
    await user.click(d.getByText('保存连接'))
    await waitFor(() => expect((d.getByText('总结偏好') as HTMLButtonElement).disabled).toBe(false))
    await user.click(d.getByText('总结偏好'))
    await user.click(d.getByRole('switch', { name: '下载后自动总结' }))
    await user.click(d.getByText('保存偏好'))
    expect(call).toHaveBeenCalledWith('ai.configure', expect.objectContaining({ auto: true, profile: 'p' }))
  })
  it('keeps a CLI choice independent from the HTTP endpoint', async () => {
    store.ai = structuredClone(initialAI)
    const user = mount()
    await user.click(byButton('AI 总结'))
    await user.click(byButton('AI 设置'))
    await user.click(screen.getByRole('combobox', { name: '接口类型' }))
    await user.click(screen.getByRole('option', { name: 'Codex CLI' }))
    expect((screen.getByLabelText('中转地址（可选）') as HTMLInputElement).value).toBe('')
    await user.click(byButton('检测 CLI'))
    expect(call).toHaveBeenCalledWith(
      'ai.test',
      expect.objectContaining({
        profile: expect.objectContaining({ kind: 'codex', baseUrl: '', apiKey: '' }),
      }),
    )
  })
})
