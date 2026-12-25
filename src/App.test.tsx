// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { defaults, type Clip, type Snapshot, type Task } from './model'
import App from './App'
import * as api from './api'

vi.mock('./api', () => ({
  desktop: true,
  call: vi.fn(),
  chooseFiles: vi.fn(),
  chooseCookies: vi.fn(),
  chooseFolder: vi.fn(),
  clipboardText: vi.fn(),
  copyText: vi.fn(),
  fileDrop: () => () => {},
}))
const mock = vi.mocked(api.call)
const url = 'https://www.youtube.com/watch?v=aqz-KE-bpKQ'
const clip: Clip = {
  platform: 'youtube',
  title: 'Big Buck Bunny',
  url,
  author: 'Blender',
  thumbnail: '',
  duration: 634,
  qualities: [2160, 720],
}
let store: Snapshot
const task = (data: Partial<Task> = {}): Task => ({
  ...defaults,
  ...clip,
  id: 'job1',
  progress: 5,
  eta: 42,
  speed: 150000,
  downloaded: 42,
  total: 1000,
  stage: '正在下载',
  status: 'running',
  createdAt: 1700000000,
  updatedAt: 1700000000,
  error: '',
  path: '',
  ...data,
})
const submit = async (op: string, payload?: object) => {
  if (op === 'state') return structuredClone(store)
  if (op === 'links') return [url]
  if (op === 'inspect') return [clip]
  if (op === 'add') return { added: ['a'], duplicates: [] }
  if (op === 'removeTasks') {
    const { ids, deleteFiles } = payload as { ids: string[]; deleteFiles: boolean }
    store.items = store.items.filter((row) => !ids.includes(row.id))
    return { removed: ids.length, files: deleteFiles ? ids.length : 0, failed: 0, missing: 0, reason: '' }
  }
  if (op === 'configure') {
    Object.assign(store.settings, payload)
    return store.settings
  }
  if (op === 'exists') return true
  if (op === 'models') return ['qwen3:8b', 'local:latest']
  if (op === 'check') return { ...store.versions, available: false, latest: '1' }
  return null
}
function setup() {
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
    engine: '1',
    versions: { current: '1', bundled: '1', external: false, ejs: '2' },
    items: [],
    settings: { ...defaults, directory: 'C:\\下载' },
  }
  mock.mockImplementation(submit)
})
afterEach(cleanup)

describe('Desktop interactions', () => {
  it('recovers old videos through the desktop queue without offering to delete originals', async () => {
    const user = setup()
    vi.mocked(api.chooseFolder).mockResolvedValue('D:/Old/downloads')
    mock.mockImplementation(async (op, payload) => {
      if (op !== 'recoverDownloads') return submit(op, payload)
      store.items = [
        task({ status: 'completed', platform: 'saved', url: '', path: 'D:/Old/downloads/test.mp4' }),
      ]
      return { added: 1, skipped: 0 }
    })
    await user.click(screen.getByRole('button', { name: '找回下载' }))
    expect(mock).toHaveBeenCalledWith('recoverDownloads', { folder: 'D:/Old/downloads' })
    await user.click(await screen.findByRole('button', { name: '任务详情' }))
    expect(screen.getByText('D:/Old/downloads/test.mp4')).toBeTruthy()
    expect(screen.queryByText('视频链接', { selector: 'dt' })).toBeNull()
    await user.click(screen.getByRole('button', { name: '移除记录' }))
    expect(screen.getByRole('checkbox', { name: '同时删除本地文件' }).hasAttribute('disabled')).toBe(true)
  })

  it('keeps site names available on the icon-only download toolbar', async () => {
    const user = setup()
    const group = screen.getByRole('group', { name: '可解析的视频来源' })
    expect(group.textContent).toBe('')
    for (const name of ['YouTube', 'X', '抖音', '哔哩哔哩', '其他网站']) {
      expect(within(group).getByRole('img', { name })).toBeTruthy()
      expect(within(group).getByTitle(name)).toBeTruthy()
    }
    await user.click(screen.getByRole('button', { name: '搜索任务与笔记' }))
    expect(screen.getByRole('searchbox', { name: '搜索任务与笔记' })).toBeTruthy()
  })

  it('keeps the current wallpaper after invalid input and supports direct selection', async () => {
    const user = setup()
    expect(screen.queryByRole('button', { name: /壁纸/ })).toBeNull()
    await user.click(screen.getByRole('button', { name: '下载设置' }))
    const dialog = within(screen.getByRole('dialog', { name: '设置' }))
    await user.click(dialog.getByRole('button', { name: '壁纸' }))
    const invalid = new File(['no'], 'other.txt', { type: 'text/plain' })
    fireEvent.change(dialog.getByLabelText('选择壁纸图片'), { target: { files: [invalid] } })
    expect((await dialog.findByRole('alert')).textContent).toContain('JPG')
    expect(screen.getByLabelText('轻存').style.backgroundImage).toContain('forest.webp')
    await user.click(dialog.getByRole('button', { name: '星夜' }))
    expect(screen.getByLabelText('轻存').style.backgroundImage).toContain('stars.webp')
    await user.click(dialog.getByRole('button', { name: '保存设置' }))
    expect(localStorage.getItem('reelink.wallpaper')).toBe('stars')
  })

  it('previews one continuous wallpaper, cancels all drafts and restores the saved scope after restart', async () => {
    const user = setup()
    const button = (name: string) => screen.getByRole('button', { name })
    const full = () => screen.getByRole('switch', { name: '全屏壁纸' })
    const canvas = () => document.querySelector<HTMLElement>('.wall-canvas')
    const open = async () => {
      await user.click(button('下载设置'))
      await user.click(button('壁纸'))
    }
    await open()
    expect(full().getAttribute('aria-checked')).toBe('false')
    await user.click(full())
    await user.click(button('山湖'))
    await user.click(button('深色石墨'))
    fireEvent.change(screen.getByRole('slider', { name: '右侧工作区模糊度' }), { target: { value: '3' } })
    expect(canvas()?.style.backgroundImage).toContain('lake.webp')
    expect(screen.getByRole('main').style.getPropertyValue('--wall-blur')).toBe('3px')
    expect(screen.getByLabelText('轻存').style.backgroundImage).toBe('')
    await user.click(button('外观'))
    await user.click(button('取消'))
    expect(document.documentElement.dataset.theme).toBe('mist')
    expect(canvas()).toBeNull()
    expect(screen.getByLabelText('轻存').style.backgroundImage).toContain('forest.webp')
    expect(localStorage.getItem('reelink.wallpaperGlass')).toBeNull()
    await open()
    await user.click(full())
    await user.click(button('星夜'))
    await user.click(button('下载'))
    await user.click(button('保存设置'))
    cleanup()
    const next = setup()
    expect(canvas()?.style.backgroundImage).toContain('stars.webp')
    await next.click(button('历史记录'))
    expect(canvas()?.style.backgroundImage).toContain('stars.webp')
    await next.click(button('下载设置'))
    await next.click(button('壁纸'))
    await next.click(full())
    await next.click(button('保存设置'))
    expect(canvas()).toBeNull()
    expect(screen.getByLabelText('轻存').style.backgroundImage).toContain('stars.webp')
    expect(mock.mock.calls.some(([method]) => method === 'configure')).toBe(false)
  })

  it('upgrades shared wallpaper values and keeps five independent controls per theme and glass mode', async () => {
    localStorage.setItem('reelink.wallpaperFull', '1')
    localStorage.setItem(
      'reelink.wallpaperGlass',
      JSON.stringify({
        'mist.frosted': { blur: 12, transparency: 66 },
        'graphite.frosted': {
          blur: 9,
          transparency: 47,
          workspace: { blur: -1, transparency: 103 },
          cardTransparency: 101,
        },
      }),
    )
    const names = [
      '左侧导航模糊度',
      '左侧导航透明度',
      '右侧工作区模糊度',
      '右侧工作区透明度',
      '右侧卡片透明度',
    ]
    const slider = (name: string) => screen.getByRole('slider', { name }) as HTMLInputElement
    const read = () => names.map((name) => slider(name).valueAsNumber)
    const set = (values: number[]) =>
      names.forEach((name, i) => fireEvent.change(slider(name), { target: { value: String(values[i]) } }))
    let user = setup()
    const click = (name: string) => user.click(screen.getByRole('button', { name }))
    const open = async () => {
      await click('下载设置')
      await click('壁纸')
    }
    const mist = [4, 68, 18, 42, 71]
    const graphite = [25, 54, 0, 97, 38]
    await open()
    expect(read()).toEqual([12, 66, 12, 66, 16])
    set(mist)
    const side = screen.getByLabelText('轻存').style
    const work = screen.getByRole('main').style
    expect(side.getPropertyValue('--wall-blur')).toBe('4px')
    expect(side.getPropertyValue('--wall-alpha')).toBe('0.32')
    expect(work.getPropertyValue('--wall-blur')).toBe('18px')
    expect(work.getPropertyValue('--wall-alpha')).toBe('0.58')
    expect(work.getPropertyValue('--card-opacity')).toBe('29%')
    await click('深色石墨')
    expect(read()).toEqual([9, 47, 9, 47, 16])
    set(graphite)
    await click('保存设置')
    cleanup()
    user = setup()
    await open()
    expect(read()).toEqual(graphite)
    await click('雾蓝')
    expect(read()).toEqual(mist)
    const scope = () => user.click(screen.getByRole('switch', { name: '全屏壁纸' }))
    await scope()
    expect(screen.getAllByRole('slider')).toHaveLength(2)
    expect(screen.getByRole('main').style.getPropertyValue('--card-opacity')).toBe('')
    await scope()
    expect(read()).toEqual(mist)
    await click('恢复默认参数')
    expect(read()).toEqual([6, 55, 6, 55, 16])
    await click('取消')
    await user.click(screen.getByRole('switch', { name: '清透玻璃' }))
    await open()
    expect(read()).toEqual([1, 75, 1, 75, 16])
    await click('取消')
    await user.click(screen.getByRole('switch', { name: '清透玻璃' }))
    await open()
    expect(read()).toEqual(graphite)
    await click('雾蓝')
    expect(read()).toEqual(mist)
  })

  it('keeps completed downloads in the arrow preview and opens the original task dialog', async () => {
    store.items = [
      task({ status: 'completed', title: '旧任务', updatedAt: 1 }),
      task({ id: 'local', title: '本地转换', status: 'completed', platform: 'local' }),
      task({ id: 'busy', title: '正在下载' }),
      task({ id: 'new', title: '新任务', status: 'completed', updatedAt: 5 }),
    ]
    const user = setup()
    await screen.findByText('新任务')
    await user.click(screen.getByRole('button', { name: '历史记录速览' }))
    const preview = within(screen.getByRole('dialog', { name: '最近下载' }))
    expect(screen.getByRole('heading', { name: '视频下载' })).toBeTruthy()
    expect(
      preview
        .getAllByRole('button')
        .map((button) => button.title)
        .filter(Boolean),
    ).toEqual(['新任务', '旧任务'])
    await user.click(preview.getByText('新任务'))
    const dialog = within(await screen.findByRole('dialog', { name: '任务详情' }))
    expect(dialog.getByRole('heading', { name: '新任务' })).toBeTruthy()
    await user.click(dialog.getByRole('button', { name: '关闭' }))
    await user.click(screen.getByRole('button', { name: '历史记录' }))
    expect(screen.getByRole('heading', { name: /^历史记录\s*3$/ })).toBeTruthy()
  })

  it('persists glass controls and switches the theme without changing fonts or desktop settings', async () => {
    const appearance = { theme: 'mist', typeface: 'classic', latin: 'geist', size: 16 }
    localStorage.setItem('reelink.appearance', JSON.stringify(appearance))
    const user = setup()
    await user.click(screen.getByRole('button', { name: '切换主题' }))
    expect(document.documentElement.dataset.theme).toBe('graphite')
    expect(JSON.parse(localStorage.getItem('reelink.appearance')!)).toEqual({
      ...appearance,
      theme: 'graphite',
    })
    await user.click(screen.getByRole('switch', { name: '清透玻璃' }))
    await user.click(screen.getByRole('switch', { name: '专注模式' }))
    await user.click(screen.getByRole('button', { name: '下载设置' }))
    await user.click(screen.getByRole('button', { name: '壁纸' }))
    await user.click(screen.getByRole('button', { name: '山湖' }))
    await user.click(screen.getByRole('button', { name: '保存设置' }))
    cleanup()
    const next = setup()
    expect(screen.getByRole('switch', { name: '清透玻璃', checked: true })).toBeTruthy()
    expect(screen.getByRole('switch', { name: '专注模式', checked: true })).toBeTruthy()
    expect(screen.getByLabelText('轻存').style.backgroundImage).toContain('lake.webp')
    await next.click(screen.getByRole('button', { name: '外观设置' }))
    expect(screen.getByRole('button', { name: '外观', pressed: true })).toBeTruthy()
    await next.click(screen.getByRole('button', { name: '雾蓝' }))
    await next.click(screen.getByRole('button', { name: '取消' }))
    expect(document.documentElement.dataset.theme).toBe('graphite')
    expect(mock.mock.calls.some(([method]) => method === 'configure')).toBe(false)
  })

  it('keeps a link draft across page changes, restores the input and ignores shortcuts inside a dialog', async () => {
    const user = setup()
    const draft = 'BV1xx411c7mD'
    await user.type(screen.getByLabelText('视频链接'), draft)
    await user.keyboard('{Control>}2{/Control}')
    expect(screen.getByRole('heading', { name: '格式转换' })).toBeTruthy()
    await user.keyboard('{Control>}l{/Control}')
    const input = (await screen.findByLabelText('视频链接')) as HTMLTextAreaElement
    await waitFor(() => expect(document.activeElement).toBe(input))
    expect(input.value).toBe(draft)
    await user.keyboard('{F1}')
    expect(await screen.findByRole('dialog', { name: '键盘快捷键' })).toBeTruthy()
    await user.keyboard('{Control>}5{/Control}')
    expect(screen.getByRole('heading', { name: '视频下载' })).toBeTruthy()
    expect(mock.mock.calls.every(([method]) => method === 'state' || method === 'bootstrap')).toBe(true)
  })

  it('can switch layouts without losing text, then restores the layout and sidebar on reopen', async () => {
    const user = setup()
    await user.type(screen.getByLabelText('视频链接'), 'test')
    expect(screen.getByRole('button', { name: '左右布局', pressed: true })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: '上下布局' }))
    expect((screen.getByLabelText('视频链接') as HTMLTextAreaElement).value).toBe('test')
    await user.keyboard('{Control>}b{/Control}')
    expect(screen.getByRole('button', { name: '展开侧栏' })).toBeTruthy()
    cleanup()
    const reopened = setup()
    expect(screen.getByRole('button', { name: '上下布局', pressed: true })).toBeTruthy()
    expect(screen.getByRole('button', { name: '展开侧栏' })).toBeTruthy()
    await reopened.click(screen.getByRole('button', { name: '左右布局' }))
    expect(screen.getByRole('button', { name: '左右布局', pressed: true })).toBeTruthy()
    expect((screen.getByLabelText('视频链接') as HTMLTextAreaElement).value).toBe('')
  })

  it('keeps the two queue filters independent and shows new jobs after submitting a preview', async () => {
    store.items = [
      task(),
      task({ id: 'done', title: '已完成的测试任务', status: 'completed', progress: 100 }),
    ]
    const user = setup()
    await screen.findByText('已完成的测试任务')
    await user.click(screen.getByRole('button', { name: '未完成' }))
    expect(screen.queryByText('已完成的测试任务')).toBeNull()
    await user.click(screen.getByRole('button', { name: '格式转换' }))
    expect(screen.getByRole('button', { name: '全部', pressed: true })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: '视频下载' }))
    expect(screen.getByRole('button', { name: '未完成', pressed: true })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: '异常' }))
    expect(screen.getByText('没有匹配的任务')).toBeTruthy()
    await user.type(screen.getByLabelText('视频链接'), url)
    await user.click(screen.getByRole('button', { name: '解析链接' }))
    await user.click(await screen.findByRole('button', { name: '开始下载' }))
    expect(await screen.findByRole('button', { name: '全部', pressed: true })).toBeTruthy()
    expect(screen.getByText('已完成的测试任务')).toBeTruthy()
  })

  it('keeps invalid input visible and focuses the source field', async () => {
    const user = setup()
    await user.click(screen.getByRole('button', { name: '解析链接' }))
    expect(screen.getByRole('alert').textContent).toContain('请先粘贴')
    expect(document.activeElement).toBe(screen.getByLabelText('视频链接'))
    expect(mock.mock.calls.some(([method]) => method === 'inspect')).toBe(false)
  })
  it('accepts clipboard text, changes quality with the keyboard and submits the preview', async () => {
    vi.mocked(api.clipboardText).mockResolvedValue('分享 ' + url)
    const user = setup()
    await user.click(screen.getByText('粘贴链接'))
    await user.keyboard('{Control>}{Enter}{/Control}')
    await screen.findByText(clip.title)
    await user.click(screen.getByRole('button', { name: '720p' }))
    expect(screen.getByRole('combobox', { name: '视频画质' }).textContent).toContain('720p')
    await user.click(screen.getByRole('combobox', { name: '视频画质' }))
    await user.keyboard('{End}{Enter}')
    await user.click(screen.getByLabelText('保存封面'))
    await user.click(screen.getByRole('button', { name: '开始下载' }))
    expect(mock).toHaveBeenCalledWith('add', {
      items: [expect.objectContaining({ url, quality: '360', cover: true, directory: 'C:\\下载' })],
    })
    expect((screen.getByLabelText('视频链接') as HTMLTextAreaElement).value).toBe('')
    expect(screen.getByText('已添加 1 个下载任务')).toBeTruthy()
  })
  it('leaves failed links in the text box after submitting the successful part of a batch', async () => {
    const failed = 'https://x.com/i/status/22222'
    mock.mockImplementation(async (op, payload) => {
      if (op === 'links') return [url, failed]
      if (op === 'inspect' && (payload as Clip).url === failed) throw Error('未找到视频')
      return submit(op, payload)
    })
    const user = setup()
    await user.type(screen.getByLabelText('视频链接'), '批量文案')
    await user.click(screen.getByText('解析链接'))
    await screen.findByText('未找到视频')
    await user.click(screen.getByRole('button', { name: '开始下载' }))
    expect((screen.getByLabelText('视频链接') as HTMLTextAreaElement).value).toBe(failed)
    expect(screen.getByRole('alert').textContent).toContain('已保留 1 条')
  })
  it('ignores a stale inspection reply when editing a link cancels it', async () => {
    let release!: (value: Clip[]) => void
    const reply = new Promise<Clip[]>((r) => (release = r))
    mock.mockImplementation(async (op, payload) => (op === 'inspect' ? reply : submit(op, payload)))
    const user = setup()
    const input = screen.getByLabelText('视频链接')
    await user.type(input, '文案')
    await user.click(screen.getByText('解析链接'))
    await screen.findByText('正在解析链接…')
    await user.clear(input)
    expect(mock).toHaveBeenCalledWith('stop', expect.objectContaining({ key: expect.any(String) }))
    await act(async () => release([clip]))
    expect(screen.queryByText(clip.title)).toBeNull()
    expect(screen.getByText('还没有下载任务')).toBeTruthy()
  })
  it('keeps media from the same X post distinct while filtering a duplicate entry', async () => {
    const entry = { ...clip, platform: 'x', url: 'https://x.com/i/status/1234' }
    mock.mockImplementation(async (op, payload) =>
      op === 'inspect'
        ? [
            { ...entry, index: 1 },
            { ...entry, index: 1 },
            { ...entry, index: 2, title: '片段二' },
          ]
        : submit(op, payload),
    )
    const user = setup()
    await user.click(screen.getByLabelText('展开合集 / 分 P'))
    await user.type(screen.getByLabelText('视频链接'), '两个视频')
    await user.click(screen.getByText('解析链接'))
    await screen.findByText('已选 2 项')
    await user.click(screen.getByLabelText('选择 片段二'))
    await user.click(screen.getByRole('button', { name: '开始下载' }))
    expect(mock).toHaveBeenCalledWith('add', { items: [expect.objectContaining({ index: 1 })] })
  })
  it('limits output to available local formats and sends the chosen file only', async () => {
    const path = 'C:\\素材\\音乐.flac'
    vi.mocked(api.chooseFiles).mockResolvedValue([path])
    mock.mockImplementation(async (op, payload) =>
      op === 'inspect'
        ? [{ ...clip, title: '音乐', url: path, platform: 'local', availableFormats: ['mp3'] }]
        : submit(op, payload),
    )
    const user = setup()
    await user.click(screen.getByRole('button', { name: '格式转换' }))
    await user.click(screen.getByText('选择本地文件'))
    await screen.findByText('音乐')
    expect(screen.getByRole('combobox', { name: '转换为' }).textContent).toContain('MP3')
    await user.click(screen.getByRole('button', { name: '开始转换' }))
    expect(mock).toHaveBeenCalledWith('add', {
      items: [expect.objectContaining({ url: path, format: 'mp3', platform: 'local' })],
    })
  })
  it('applies a local translation only to subtitle tasks', async () => {
    const user = setup()
    await user.click(screen.getByRole('combobox', { name: '保存格式' }))
    await user.click(screen.getByRole('option', { name: 'SRT 字幕' }))
    await user.click(screen.getByLabelText('使用本机 Ollama 翻译字幕'))
    await user.click(await screen.findByLabelText('同时显示原文'))
    await user.type(screen.getByLabelText('视频链接'), '字幕链接')
    await user.click(screen.getByText('解析链接'))
    await user.click(await screen.findByRole('button', { name: '开始下载' }))
    expect(mock).toHaveBeenCalledWith('add', {
      items: [
        expect.objectContaining({
          format: 'srt',
          translation: { model: 'qwen3:8b', language: 'zh-Hans', bilingual: true },
        }),
      ],
    })
  })
  it('previews only the two available themes, rolls back and persists local font choices', async () => {
    const user = setup()
    const root = document.documentElement
    const button = (name: string) => screen.getByRole('button', { name })
    const customize = async () => {
      await user.click(button('下载设置'))
      await user.click(button('外观'))
    }
    expect(root.dataset).toMatchObject({
      theme: 'mist',
      typeface: 'rounded',
      latin: 'nunito',
      fontSize: '14',
    })
    await customize()
    const themes = within(screen.getByRole('group', { name: '主题' })).getAllByRole('button')
    expect(themes.map((t) => t.textContent)).toEqual(['雾蓝', '深色石墨'])
    await user.click(button('深色石墨'))
    await user.click(button('增大字号'))
    expect(root.dataset).toMatchObject({ theme: 'graphite', fontSize: '15' })
    expect(localStorage.getItem('reelink.appearance')).toBeNull()
    await user.click(button('取消'))
    expect(root.dataset).toMatchObject({ theme: 'mist', fontSize: '14' })
    await customize()
    await user.click(button('深色石墨'))
    await user.click(screen.getByRole('combobox', { name: '中文字体' }))
    await user.click(screen.getByRole('option', { name: /经典宋体/ }))
    await user.click(screen.getByRole('combobox', { name: '英文字体' }))
    await user.click(screen.getByRole('option', { name: 'Geist' }))
    await user.click(button('增大字号'))
    await user.click(button('增大字号'))
    expect(root.dataset).toMatchObject({
      theme: 'graphite',
      typeface: 'classic',
      latin: 'geist',
      fontSize: '16',
    })
    await user.click(button('保存设置'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(JSON.parse(localStorage.getItem('reelink.appearance')!)).toEqual({
      theme: 'graphite',
      typeface: 'classic',
      latin: 'geist',
      size: 16,
    })
    expect(mock.mock.calls.some(([method]) => method === 'configure')).toBe(false)
    cleanup()
    const next = setup()
    expect(root.dataset).toMatchObject({
      theme: 'graphite',
      typeface: 'classic',
      latin: 'geist',
      fontSize: '16',
    })
    await next.click(button('下载设置'))
    await next.click(button('外观'))
    await next.click(button('恢复默认外观'))
    expect(root.dataset).toMatchObject({
      theme: 'mist',
      typeface: 'rounded',
      latin: 'nunito',
      fontSize: '14',
    })
    await next.click(button('取消'))
    expect(root.dataset.typeface).toBe('classic')
  })
  it('ignores invalid appearance values, supports the slider and enforces both font-size limits', async () => {
    localStorage.setItem(
      'reelink.appearance',
      JSON.stringify({ theme: 'unknown', typeface: 'not-a-font', latin: 1, size: 99 }),
    )
    const user = setup()
    const root = document.documentElement
    const button = (name: string) => screen.getByRole('button', { name })
    expect(root.dataset).toMatchObject({
      theme: 'mist',
      typeface: 'rounded',
      latin: 'nunito',
      fontSize: '14',
    })
    await user.click(button('下载设置'))
    await user.click(button('外观'))
    const slider = screen.getByRole('slider', { name: '界面字号' })
    fireEvent.change(slider, { target: { value: '15' } })
    expect(root.dataset.fontSize).toBe('15')
    for (let i = 0; i < 4; i++) await user.click(button('增大字号'))
    expect(root.dataset.fontSize).toBe('18')
    expect(button('增大字号').hasAttribute('disabled')).toBe(true)
    for (let i = 0; i < 7; i++) await user.click(button('减小字号'))
    expect(root.dataset.fontSize).toBe('12')
    expect(button('减小字号').hasAttribute('disabled')).toBe(true)
    await user.click(button('取消'))
    expect(root.dataset.fontSize).toBe('14')
  })
  it('closes the dropdown before the settings dialog and saves preferences explicitly', async () => {
    const user = setup()
    await user.click(screen.getByRole('button', { name: '下载设置' }))
    const dialog = within(screen.getByRole('dialog'))
    await user.click(dialog.getByRole('combobox', { name: '视频画质' }))
    await user.keyboard('{Escape}')
    expect(dialog.queryByRole('listbox')).toBeNull()
    await user.click(dialog.getByText('检查更新'))
    await dialog.findByText('已是最新稳定版。')
    await user.click(dialog.getByRole('combobox', { name: '同时下载任务数' }))
    await user.click(dialog.getByRole('option', { name: '3 个任务' }))
    await user.click(dialog.getByText('保存设置'))
    expect(mock).toHaveBeenCalledWith(
      'configure',
      expect.objectContaining({ concurrency: 3, clipboard: false }),
    )
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })
  it('supports pause and resume without discarding the original task id', async () => {
    const job = task()
    store.items = [job]
    mock.mockImplementation(async (op, payload) => {
      if (op === 'action') job.status = (payload as { op: string }).op === 'pause' ? 'paused' : 'queued'
      return submit(op, payload)
    })
    const user = setup()
    await user.click(await screen.findByRole('button', { name: '暂停任务' }))
    await user.click(await screen.findByRole('button', { name: '继续任务' }))
    expect(mock).toHaveBeenCalledWith('action', { id: job.id, op: 'pause' })
    expect(mock).toHaveBeenCalledWith('action', { id: job.id, op: 'resume' })
  })
  it('only offers a new download for a missing completed output and never deletes the source', async () => {
    store.items = [task({ status: 'completed', path: 'C:\\a.mp4' })]
    mock.mockImplementation(async (op, payload) => (op === 'exists' ? false : submit(op, payload)))
    const user = setup()
    await user.click(await screen.findByRole('button', { name: '任务详情' }))
    const dialog = within(screen.getByRole('dialog'))
    expect(await dialog.findByText('重新下载')).toBeTruthy()
    expect(dialog.queryByRole('button', { name: '打开文件' })).toBeNull()
    await user.click(dialog.getByText('重新下载'))
    expect(mock).toHaveBeenCalledWith('action', { id: 'job1', op: 'retry' })
  })
  it('samples only the selected export and switches between frames without another RPC', async () => {
    store.items = [task({ status: 'completed', path: 'C:\\video.mp4' })]
    mock.mockImplementation(async (op, payload) =>
      op === 'frames'
        ? [10, 50, 90].map((seconds) => ({ seconds, image: 'data:image/jpeg;base64,/9j/' }))
        : submit(op, payload),
    )
    const user = setup()
    await user.click(await screen.findByRole('button', { name: '任务详情' }))
    await user.click(screen.getByRole('button', { name: '抽查画面' }))
    await user.click(await screen.findByRole('button', { name: '00:50' }))
    expect(screen.getByRole('img', { name: '视频画面 00:50' })).toBeTruthy()
    expect(mock.mock.calls.filter(([op]) => op === 'frames')).toEqual([['frames', { id: 'job1' }]])
    await user.click(screen.getByText('返回详情'))
    expect(screen.getByRole('dialog', { name: '任务详情' })).toBeTruthy()
  })
  it('selects only finished downloads and resets the file option after cancelling', async () => {
    store.items = [
      task({ id: 'live', title: '进行中的下载' }),
      task({ id: 'one', status: 'completed', title: '已下载的视频', path: 'C:/video.mp4' }),
      task({ id: 'two', status: 'failed', title: '失败的下载' }),
      task({ id: 'local', platform: 'local', status: 'completed', title: '本地转换', path: 'C:/output.mp4' }),
    ]
    const user = setup()
    await user.click(await screen.findByRole('button', { name: '批量删除' }))
    expect(screen.getByRole('checkbox', { name: '选择 进行中的下载' }).hasAttribute('disabled')).toBe(true)
    expect(screen.queryByRole('checkbox', { name: '选择 本地转换' })).toBeNull()
    await user.click(screen.getByRole('checkbox', { name: '选择 已下载的视频' }))
    const all = screen.getByRole('checkbox', { name: '全选当前筛选结果' })
    expect(all.getAttribute('aria-checked')).toBe('mixed')
    await user.click(all)
    await user.click(screen.getByRole('button', { name: '删除' }))
    const prompt = within(screen.getByRole('dialog'))
    const check = prompt.getByRole('checkbox', { name: '同时删除本地文件' })
    expect(check.getAttribute('aria-checked')).toBe('false')
    await user.click(check)
    await user.click(prompt.getByRole('button', { name: '取消' }))
    expect(mock.mock.calls.some(([op]) => op === 'removeTasks')).toBe(false)
    await user.click(screen.getByRole('button', { name: '删除' }))
    await user.click(screen.getByRole('button', { name: '确认删除' }))
    expect(mock).toHaveBeenCalledWith('removeTasks', { ids: ['one', 'two'], deleteFiles: false })
    expect(store.items.map((t) => t.id)).toEqual(['live', 'local'])
  })
  it('drops hidden selections on filtering and sends only selected ids when files are requested', async () => {
    store.items = ['alpha', 'beta', 'gamma'].map((title) =>
      task({ id: title, title, status: 'completed', path: 'C:/' + title + '.mp4' }),
    )
    const user = setup()
    await user.click(screen.getByRole('button', { name: '历史记录' }))
    await user.click(screen.getByRole('button', { name: '批量删除' }))
    await user.click(screen.getByRole('checkbox', { name: '全选当前筛选结果' }))
    await user.type(screen.getByRole('searchbox'), 'beta')
    expect(screen.getByRole('button', { name: '删除' }).hasAttribute('disabled')).toBe(true)
    await user.click(screen.getByRole('checkbox', { name: '全选当前筛选结果' }))
    await user.click(screen.getByRole('button', { name: '删除' }))
    await user.click(screen.getByRole('checkbox', { name: '同时删除本地文件' }))
    await user.click(screen.getByRole('button', { name: '删除记录和文件' }))
    expect(mock).toHaveBeenCalledWith('removeTasks', { ids: ['beta'], deleteFiles: true })
    expect(store.items.map((t) => t.id)).toEqual(['alpha', 'gamma'])
  })
  it('supports the same choice in details and preserves records on a file error', async () => {
    store.items = [task({ status: 'completed', path: 'C:/video.mp4' })]
    mock.mockImplementation(async (op, payload) =>
      op === 'removeTasks' && (payload as { deleteFiles: boolean }).deleteFiles
        ? { removed: 0, files: 0, failed: 1, missing: 0, reason: '文件被占用。' }
        : submit(op, payload),
    )
    const user = setup()
    await user.click(await screen.findByRole('button', { name: '任务详情' }))
    await user.click(screen.getByRole('button', { name: '移除记录' }))
    const check = screen.getByRole('checkbox', { name: '同时删除本地文件' })
    await user.click(check)
    await user.click(screen.getByRole('button', { name: '删除记录和文件' }))
    expect((await screen.findByRole('alert')).textContent).toContain('文件被占用')
    expect(store.items).toHaveLength(1)
    await user.click(check)
    await user.click(screen.getByRole('button', { name: '移除记录' }))
    expect(store.items).toHaveLength(0)
  })
  it('filters the history and requires confirmation for clearing it', async () => {
    store.items = [task({ status: 'completed', path: 'C:\\a.mp4' }), task({ id: 'job2', title: 'running' })]
    const user = setup()
    await user.click(screen.getByRole('button', { name: '历史记录' }))
    await user.type(screen.getByRole('searchbox'), 'missing')
    expect(screen.getByText('没有匹配的任务')).toBeTruthy()
    await user.click(screen.getByText('重置筛选'))
    await user.click(screen.getByRole('button', { name: '清空历史' }))
    expect(mock.mock.calls.some(([method]) => method === 'removeTasks')).toBe(false)
    await user.click(within(screen.getByRole('dialog')).getByText('清空历史'))
    expect(mock).toHaveBeenCalledWith('removeTasks', { ids: ['job1'], deleteFiles: false })
  })
})
