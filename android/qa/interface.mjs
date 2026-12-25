// UI checks use only packaged assets and an isolated synthetic bridge.
// Native worker and storage tests run separately on the emulator.
import assert from 'node:assert/strict'
import { existsSync, readFileSync, mkdirSync } from 'node:fs'
import { resolve, sep } from 'node:path'
import { chromium } from 'playwright-core'
const folder = resolve('.build/android/ui')
const target = resolve('.build/android-qa/screens')
mkdirSync(target, { recursive: true })
const exe = [
  process.env.CHROMIUM_PATH,
  ...[process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA]
    .filter(Boolean)
    .flatMap((s) => [
      resolve(s, 'Microsoft/Edge/Application/msedge.exe'),
      resolve(s, 'Google/Chrome/Application/chrome.exe'),
    ]),
].find((f) => f && existsSync(f))
const browser = await chromium.launch({
  headless: true,
  executablePath: exe,
  args: ['--disable-background-networking'],
})
const version = readFileSync('android/VERSION', 'utf8').trim()
const errors = []
function install(version) {
  const demo = {
    title: '从构图到剪辑，记录一场山间日出',
    platform: 'bilibili',
    author: '山野手记',
    duration: 268,
    qualities: [1080, 720],
    url: 'https://www.bilibili.com/video/BV1xx411c7mD',
  }
  const sample = {
    ...demo,
    kind: 'download',
    id: 'a',
    createdAt: 1700000000,
    progress: 100,
    total: 31288911,
    status: 'completed',
    format: 'mp4',
    quality: '1080',
    files: [{ name: '影像笔记.mp4', size: 31288911, type: 'video/mp4', location: 'Movies/LiteSave' }],
  }
  const state = {
    build: { engine: '2026.12.12', version, arch: 'arm64-v8a' },
    items: [],
    settings: {},
    cookies: false,
  }
  const profile = {
    model: '',
    baseUrl: '',
    kind: 'chat',
    speech: 'off',
    speechModel: 'whisper-1',
    hasKey: false,
    visionModel: '',
  }
  const note = {
    id: 'n',
    title: '晨间的光线与构图',
    summary: '用斜射光表现层次，选择远近景来控制画面的节奏。',
    style: 'notes',
    source: 'subtitle',
    snippet: '用斜射光表现层次，选择远近景来控制画面的节奏。',
    model: 'sample-text',
    createdAt: 1700000000,
    updatedAt: 1,
    favorite: false,
    points: ['比较远景和近景', '使用自然光'],
    chapters: [{ start: 2, title: '光线方向', body: '寻找侧面入射的光。' }],
    mindmap: [{ title: '画面元素', children: ['主体', '背景'] }],
    actions: ['准备拍摄计划'],
    tags: ['拍摄', '构图'],
    memo: '',
    chat: [],
    segments: [{ start: 0, end: 2, text: '阳光从侧面照射。' }],
    timing: 'exact',
  }
  const other = { ...structuredClone(note), id: 'd-note', status: 'completed', model: '测试模型' }
  const permissions = {
    profiles: [
      { id: 'cli', kind: 'codex', name: '电脑登录', model: '' },
      { id: 'api', kind: 'responses', name: '测试中转', model: '测试模型' },
    ],
    settings: { style: 'notes', language: 'zh-Hans', mode: 'auto', vision: false, profile: 'api' },
    jobs: [other],
    vision: true,
    speech: 'local',
  }
  window.taskState = state
  window.calls = []
  window.ReelInk = {
    post(text) {
      const { id, action, data } = JSON.parse(text)
      window.calls.push({ action, data })
      let reply = true
      switch (action) {
        case 'state':
          reply = state
          break
        case 'pc.view':
          reply = { paired: false }
          break
        case 'pc.scan':
        case 'pc.image':
          reply = 'test-pair-qr'
          break
        case 'pc.pair':
          reply = { host: '192.168.10.22', check: '042598' }
          break
        case 'pc.check':
          reply = { paired: true, id: 'abc', host: '192.168.10.22', port: 24682 }
          break
        case 'pc.unpair':
          reply = { paired: false }
          break
        case 'pc.links':
          reply = [demo.url]
          break
        case 'pc.inspect':
          reply = [demo]
          break
        case 'pc.add':
          reply = { added: ['pc1'], duplicates: 0 }
          break
        case 'pc.change':
          reply = { paired: true, id: 'abc', host: data.host, port: data.port }
          break
        case 'pc.cache':
          reply = { id: 'n', exists: false }
          break
        case 'pc.publish':
          Object.assign(note, { peer: 'abc', remoteId: 'd-note' })
          reply = note
          break
        case 'pc.export':
          reply = 'Download/LiteSave'
          break
        case 'pc.ai.search':
          reply = ['d-note']
          break
        case 'pc.ai.start':
          reply = { added: ['d-note'], duplicates: [] }
          break
        case 'pc.ai.note':
          reply = other
          break
        case 'pc.ai.edit':
          Object.assign(other, data)
          reply = other
          break
        case 'pc.ai.ask':
          other.chat.push(
            { role: 'user', content: data.question },
            { role: 'assistant', content: '日出前的景别变化。' },
          )
          break
        case 'pc.state':
          reply = {
            version: '2.1.2',
            allowed: !!(data.ai && window.granted),
            ...(data.ai && window.granted ? permissions : {}),
            items: [
              {
                ...sample,
                title: '遥远的山谷 · 日出',
                id: 'desktop',
                files: [],
                attachments: [{ index: 1, format: 'srt' }],
              },
            ],
            inbox: [{ id: 'upload', name: '山间的清晨.mp4', size: 1200000, createdAt: 1700000000 }],
          }
          break
        case 'ai.view':
          reply = profile
          break
        case 'ai.save':
          Object.assign(profile, { model: data.model, baseUrl: data.baseUrl })
          reply = profile
          break
        case 'ai.test':
          reply = '验证成功'
          break
        case 'ai.models':
          reply = ['sample-text']
          break
        case 'pick':
          reply = [{ ref: 'test', name: '山日与云海.mp4', size: 1200000 }]
          break
        case 'create':
          state.items.unshift({
            ...sample,
            id: 'c-' + data.kind,
            kind: data.kind,
            title: data.kind === 'summary' ? note.title : '转换成品',
            platform: 'local',
            noteId: data.kind === 'summary' ? 'n' : undefined,
          })
          reply = { added: ['c'] }
          break
        case 'notes':
          reply = [note]
          break
        case 'note':
          reply = note
          break
        case 'note.edit':
          Object.assign(note, data)
          reply = note
          break
        case 'ai.ask':
          note.chat.push(
            { role: 'user', content: data.question },
            { role: 'assistant', content: '侧面入射的光。' },
          )
          reply = note
          break
        case 'note.export':
          reply = 'Download/LiteSave'
          break
        case 'paste':
          reply = demo.url
          break
        case 'links':
          reply = [demo.url]
          break
        case 'inspect':
          reply = [demo]
          break
        case 'add':
          state.items = [
            sample,
            {
              ...sample,
              id: 'b',
              title: '旅行观察 · 沿着山谷看四季变化',
              platform: 'youtube',
              status: 'running',
              progress: 42,
              stage: '正在下载',
              speed: 2470000,
              files: [],
            },
          ]
          reply = { added: ['a'], duplicates: 0 }
          break
        case 'remove':
          state.items = state.items.filter((t) => !data.ids.includes(t.id))
          reply = data.ids.length
          break
        case 'configure':
          Object.assign(state.settings, data)
          break
        case 'diagnostic':
          reply = { engine: state.build.engine, qjs: '正常' }
          break
        case 'action':
          state.items.find((t) => t.id === data.id).status = data.op === 'pause' ? 'paused' : 'running'
          break
      }
      setTimeout(() => window.inkMessage({ id, data: JSON.parse(JSON.stringify(reply)) }), 10)
    },
  }
}
async function test(width, height) {
  const page = await browser.newPage({
    viewport: { width, height },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 1,
    locale: 'zh-CN',
    reducedMotion: 'reduce',
  })
  const tag = width + 'x' + height
  page.setDefaultTimeout(4500)
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  await page.route('**/*', (r) => {
    const u = new URL(r.request().url())
    const file = resolve(folder, '.' + u.pathname)
    if (u.host !== 'appassets.androidplatform.net' || !file.startsWith(folder + sep) || !existsSync(file))
      return r.abort()
    return r.fulfill({ path: file })
  })
  if (width === 320) {
    await page.addInitScript(() => Object.defineProperty(navigator, 'hardwareConcurrency', { value: 1 }))
  }
  await page.addInitScript(install, version)
  await page.goto('https://appassets.androidplatform.net/index.html')
  const tap = async (text) => page.getByText(text, { exact: true }).first().click()
  const shot = async (name) => {
    await page.evaluate(() => document.fonts.ready)
    const overflow = await page.evaluate(() =>
      [...document.querySelectorAll('main,.page,.sheet-body,.card,nav,.field,.shade')]
        .filter((e) => e.scrollWidth > e.clientWidth + 1)
        .map((e) => [e.className, e.clientWidth, e.scrollWidth]),
    )
    assert.deepEqual(overflow, [], tag + ' ' + name + ' ' + JSON.stringify(overflow))
    assert.ok(
      await page.evaluate(() =>
        [...document.querySelectorAll('.sheet')].every((el) => el.getBoundingClientRect().top >= -0.5),
      ),
      'panel cut off',
    )
    assert.ok(
      await page.evaluate(
        () =>
          new Set(
            [...document.querySelectorAll('.platforms .platform')].map((el) =>
              Math.round(el.getBoundingClientRect().y),
            ),
          ).size <= 2,
      ),
      'wrapped platform selector',
    )
    await page.screenshot({ path: resolve(target, tag + '-' + name + '.png') })
  }
  try {
    await page.getByText('解析链接', { exact: true }).waitFor()
    assert.equal(await page.title(), '轻存 · LiteSave')
    assert.equal(await page.locator('.brand b').textContent(), '轻存')
    assert.equal(await page.locator('.brand span').textContent(), 'LiteSave')
    if (width === 320) {
      assert.ok(await page.evaluate(() => document.documentElement.classList.contains('low-power')))
    }
    await shot('home')
    await tap('最高画质')
    await shot('quality')
    await tap('1080p')
    await tap('粘贴链接')
    await page.waitForFunction(() => document.querySelector('textarea').value.length > 2)
    await tap('解析链接')
    await page
      .getByText(/下载到手机/)
      .first()
      .waitFor()
    const actions = () =>
      page.evaluate(() => window.calls.map((c) => c.action).filter((op) => ['links', 'inspect'].includes(op)))
    assert.deepEqual(await actions(), ['inspect'])
    if (width === 390) {
      await page.getByRole('button', { name: '关闭', exact: true }).click()
      await page.locator('textarea').fill('分享内容 BV1xx411c7mD\nhttps://example.org/clip.mp4')
      await tap('解析链接')
      await page
        .getByText(/下载到手机/)
        .first()
        .waitFor()
      assert.deepEqual(await actions(), ['inspect', 'links', 'inspect'])
    }
    await shot('preview')
    await page
      .getByText(/下载到手机/)
      .first()
      .click()
    await page
      .getByText(/从构图到剪辑/)
      .first()
      .waitFor()
    await page.evaluate(() => document.querySelector('main').scrollTo(0, 9999))
    await shot('queue')
    await tap('历史记录')
    await tap('批量删除')
    await tap('全选可删除项')
    await page.getByText(/删除 1 项/).click()
    assert.equal(await page.locator('.option[aria-pressed=false]').count(), 1)
    await shot('delete')
    await page.getByText(/同时删除/).click()
    await tap('删除记录和文件')
    await page.waitForFunction(() => window.calls.some((c) => c.action === 'remove' && c.data.deleteFiles))
    const nav = async (s) => page.getByRole('navigation').getByText(s, { exact: true }).click()
    const back = () => page.evaluate(() => window.inkBack())
    await nav('转换')
    await shot('convert')
    await tap('选择本机文件')
    await page.getByText('山日与云海.mp4').first().waitFor()
    await tap('开始转换')
    await page.getByText('转换成品').first().waitFor()
    await nav('AI 总结')
    await shot('summary')
    await tap('AI 设置')
    await page.getByLabel('API 基础地址').fill('https://example.org/v1')
    await tap('获取模型列表')
    await page.getByRole('combobox', { name: '可用模型' }).selectOption('sample-text')
    await page.getByRole('combobox', { name: '无字幕时的语音服务' }).selectOption('local')
    await shot('ai-settings')
    await tap('保存设置')
    await tap('粘贴文字')
    await page.getByPlaceholder('粘贴讲稿、字幕正文或会议记录').fill('这是一条测试素材。')
    await tap('开始总结')
    await page.getByText('晨间的光线与构图').first().waitFor()
    await nav('知识库')
    await page.getByText('晨间的光线与构图').first().waitFor()
    await shot('library')
    await tap('晨间的光线与构图')
    await page.getByText('核心要点', { exact: true }).waitFor()
    await shot('reader')
    await page.getByLabel('收藏笔记').click()
    await page.getByLabel('取消收藏').waitFor()
    await tap('编辑')
    await page.getByPlaceholder('记录自己的想法').fill('测试要点')
    await back()
    await page.getByText('放弃修改').waitFor()
    await tap('返回')
    await tap('保存笔记')
    await page.getByText('测试要点', { exact: true }).first().waitFor()
    await tap('追问')
    await page.getByPlaceholder('针对这篇笔记提问').fill('如何控制光线？')
    await page.getByLabel('发送问题').click()
    await page.getByText('侧面入射的光。', { exact: true }).first().waitFor()
    await page.getByLabel('导出笔记').click()
    await page.getByRole('combobox', { name: '导出格式' }).selectOption('srt')
    await tap('保存到手机')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'note.export' && c.data.text.includes('00:00:02,000')),
    )
    await back()
    const devices = () => page.getByRole('button', { name: '切换设备' }).click()
    const remoteNav = async (s) =>
      page.getByRole('navigation', { name: '电脑导航' }).getByText(s, { exact: true }).click()
    await nav('下载')
    await devices()
    await shot('device')
    await tap('连接电脑')
    await shot('pair')
    await tap('扫描配对二维码')
    await page.getByText('042598').waitFor()
    await shot('confirm')
    await page.getByText('电脑下载').first().waitFor()
    await page.getByText('遥远的山谷 · 日出').first().waitFor()
    await shot('pc')
    await tap('粘贴链接')
    await tap('在电脑上解析')
    await page
      .getByText(/下载到电脑 ·/)
      .first()
      .click()
    await page.waitForFunction(() => window.calls.some((c) => c.action === 'pc.add' && c.data.items[0].url))
    await remoteNav('电脑历史')
    assert.equal(await page.getByText('批量删除').count(), 0)
    await tap('遥远的山谷 · 日出')
    await page.getByText('接收字幕', { exact: true }).waitFor()
    await shot('pull')
    await tap('保存到手机')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'create' && c.data.kind === 'pull'),
    )
    await tap('发送到电脑')
    await tap('确认发送')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'create' && c.data.kind === 'push'),
    )
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
    await shot('transfer')
    await remoteNav('转换')
    await tap('选择素材')
    await tap('山间的清晨.mp4')
    await shot('pc-convert')
    await tap('在电脑上转换')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'pc.add' && c.data.items[0].receipt),
    )
    await remoteNav('AI 总结')
    await page.getByText('等待电脑授权', { exact: true }).waitFor()
    await shot('pc-consent')
    await page.evaluate(() => {
      window.granted = true
    })
    await tap('重新检查授权')
    await tap('选择电脑任务')
    await tap('遥远的山谷 · 日出')
    await page.getByRole('combobox', { name: '电脑总结服务' }).selectOption('cli')
    await shot('pc-summary')
    await tap('在电脑上总结')
    await page.waitForFunction(() =>
      window.calls.some(
        (c) => c.action === 'pc.ai.start' && c.data.taskId === 'desktop' && c.data.options.profile === 'cli',
      ),
    )
    await tap('已发送')
    await tap('选择素材')
    await tap('山间的清晨.mp4')
    await page.getByRole('combobox', { name: '电脑总结服务' }).selectOption('api')
    await tap('在电脑上总结')
    await page.waitForFunction(() =>
      window.calls.some(
        (c) => c.action === 'pc.ai.start' && c.data.receipt === 'upload' && c.data.options.profile === 'api',
      ),
    )
    await tap('视频链接')
    await tap('粘贴')
    await page.waitForFunction(() => document.querySelector('textarea').value.length > 1)
    await tap('在电脑上解析')
    await page.getByText('下载并总结', { exact: true }).waitFor()
    await shot('pc-link')
    await tap('下载并总结')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'pc.add' && c.data.summary?.profile === 'api'),
    )
    await tap('知识库')
    await page.getByPlaceholder('搜索标题、正文、标签或个人笔记').fill('晨')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'pc.ai.search' && c.data.query === '晨'),
    )
    await tap('晨间的光线与构图')
    await page.getByText('保存到本机知识库', { exact: true }).first().waitFor()
    await shot('remote-reader')
    await tap('保存到本机知识库')
    await tap('确认保存')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'pc.cache' && c.data.id === 'd-note'),
    )
    await tap('编辑')
    await page.getByPlaceholder('记录自己的想法').fill('电脑端笔记')
    await tap('保存笔记')
    await page.getByText('电脑端笔记', { exact: true }).first().waitFor()
    await tap('追问')
    await page.getByPlaceholder('针对这篇笔记提问').fill('本段讲的重点？')
    await page.getByLabel('发送问题').click()
    await page.getByText('日出前的景别变化。', { exact: true }).waitFor()
    await page.getByLabel('导出笔记').click()
    await tap('保存到手机')
    await page.waitForFunction(() =>
      window.calls.some((c) => c.action === 'pc.export' && c.data.text.includes('电脑端笔记')),
    )
    await back()
    await devices()
    await tap('更改电脑地址')
    await page.getByLabel('电脑 IPv4 地址').fill('100.88.10.6')
    await shot('vpn')
    await tap('验证并连接')
    await page.getByText('已连接 · 100.88.10.6', { exact: true }).waitFor()
    await devices()
    await tap('本机')
    await nav('知识库')
    await tap('晨间的光线与构图')
    await tap('发送到电脑知识库')
    await shot('to-computer')
    await tap('确认发送')
    await page.waitForFunction(() =>
      window.calls.some(
        (c) => c.action === 'pc.publish' && c.data.asCopy && !c.data.personal && c.data.transcript,
      ),
    )
    await tap('同步到电脑')
    await tap('确认同步')
    await page.waitForFunction(() => window.calls.some((c) => c.action === 'pc.publish' && !c.data.asCopy))
    await page.getByText('确认同步', { exact: true }).waitFor({ state: 'detached' })
    await back()
    await devices()
    await tap('解除配对')
    await tap('在两端解除配对')
    await tap('我的')
    await tap('石墨')
    await tap('界面字号')
    await tap('大号 · 120%')
    await shot('me')
    await nav('AI 总结')
    await tap('本机素材')
    await shot('summary-large')
    await tap('从历史选择')
    await tap('转换成品')
    await shot('summary-doc')
    await page.getByRole('navigation').getByText('下载', { exact: true }).click()
    await shot('large')
    await page.evaluate(() => window.inkMessage({ event: 'share', data: 'https://example.org/video' }))
    await page.waitForFunction(() => document.querySelector('textarea').value.includes('example.org'))
    await tap('下载选项')
    await shot('extras')
    console.log('PASS', tag)
  } catch (e) {
    console.error((await page.locator('body').innerText()).slice(-520), errors)
    await shot('error')
    throw e
  } finally {
    await page.close()
  }
}
try {
  for (const [w, h] of [
    [390, 820],
    [320, 640],
    [360, 750],
    [430, 900],
    [740, 345],
  ])
    await test(w, h)
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
