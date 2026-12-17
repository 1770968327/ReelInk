// Optional desktop UI regression test. Serve only the production build and a synthetic local queue.
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { resolve, sep } from 'node:path'
import { chromium } from 'playwright-core'

const root = resolve('dist')
const browserPath = [
  process.env.CHROMIUM_PATH,
  ...[process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA]
    .filter(Boolean)
    .flatMap((folder) => [
      resolve(folder, 'Microsoft/Edge/Application/msedge.exe'),
      resolve(folder, 'Google/Chrome/Application/chrome.exe'),
    ]),
].find((path) => path && existsSync(path))
assert.ok(browserPath, 'Set CHROMIUM_PATH to an installed Chromium browser.')
const browser = await chromium.launch({
  executablePath: browserPath,
  headless: true,
  args: ['--disable-background-networking'],
})

function mockDesktop(manifest) {
  const settings = {
    format: 'mp4',
    quality: 'best',
    cover: false,
    subtitles: false,
    directory: 'D:/ReelInk/Downloads',
    concurrency: 2,
    clipboard: false,
  }
  const titles = [
    '影像手记 · 山间日出',
    '在海边拍摄日落',
    '一场雨后的森林',
    '湖畔的清晨',
    '雪山与星轨 · 延时摄影',
  ]
  const items = ['running', 'queued', 'completed', 'completed', 'completed'].map((status, index) => ({
    ...settings,
    id: String(index),
    status,
    progress: status === 'running' ? 62 : 0,
    speed: 0,
    downloaded: status === 'running' ? 87420000 : 0,
    total: 141000000 - index * 17200000,
    eta: null,
    stage: status === 'running' ? '保存视频' : '',
    error: '',
    path: status === 'completed' ? `D:/ReelInk/Downloads/demo-${index}.mp4` : '',
    createdAt: 1700000000,
    updatedAt: 1700000000,
    title: titles[index],
    author: 'ReelInk Studio',
    url: 'https://example.org/' + index,
    platform: 'web',
    thumbnail: '',
    duration: 96 + 13 * index,
    actualQuality: 1080,
  }))
  window.isTauri = true
  window.__TAURI_INTERNALS__ = {
    metadata: { currentWindow: { label: 'main' }, currentWebview: { label: 'main' } },
    transformCallback: () => 1,
    unregisterCallback() {},
    async invoke(command, args) {
      if (command !== 'service') return 1
      if (args.action === 'bootstrap') return { items, settings }
      if (args.action === 'component.list')
        return {
          warm: true,
          items: manifest.map(({ id, version, size, download }, i) => ({
            id,
            version,
            size,
            download,
            installed: i === 0,
            busy: i === 1,
            stage: '正在下载',
            done: Math.round(download * 0.52),
          })),
        }
      if (args.action === 'state')
        return {
          items,
          settings,
          engine: 'fixture',
          versions: { current: 'fixture', bundled: 'fixture', external: false, ejs: 'fixture' },
        }
      if (args.action === 'exists') return false
      throw new Error('Unexpected service call ' + args.action)
    },
  }
}

async function exercise(width, height, scale) {
  const page = await browser.newPage({
    viewport: { width, height },
    deviceScaleFactor: scale,
    locale: 'zh-CN',
    reducedMotion: 'reduce',
    serviceWorkers: 'block',
  })
  const errors = []
  page.on('pageerror', (err) => errors.push(err.message))
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    const path = resolve(root, url.pathname === '/' ? 'index.html' : url.pathname.slice(1))
    if (url.origin !== 'https://test.invalid' || !path.startsWith(root + sep) || !existsSync(path))
      return route.abort()
    return route.fulfill({ path })
  })
  const specs = JSON.parse(readFileSync('src-tauri/resources/components.json', 'utf-8'))
  await page.addInitScript(
    mockDesktop,
    specs.map((s) => ({
      id: s.id,
      version: s.version,
      size: s.assets.flatMap((a) => a.files).reduce((n, v) => n + v.size, 0),
      download: s.assets.reduce((n, v) => n + v.size, 0),
    })),
  )
  await page.goto('https://test.invalid/')
  const button = (name) => page.getByRole('button', { name, exact: true })
  const seeReady = () => page.getByText('引擎就绪', { exact: true }).waitFor({ state: 'attached' })
  await seeReady()
  await page.evaluate(() => document.fonts.ready)
  const checkBatch = async (name) => {
    const inspect = async () => {
      const clipped = await page.evaluate(() =>
        [
          ...document.querySelectorAll(
            '.removal-bar,.board-head,.task-main,.history-top,.dialog-body,.desk,.removal-option,.queue-options',
          ),
        ]
          .filter((el) => el.clientWidth && el.scrollWidth > el.clientWidth + 1)
          .map((el) => el.className),
      )
      assert.deepEqual(clipped, [], name + ' ' + width + ' ' + clipped.join(','))
    }
    const capture = async (suffix) => {
      if (process.env.REELINK_SCREENSHOTS && (width === 1180 || width === 790))
        await page.screenshot({
          path: resolve(process.env.REELINK_SCREENSHOTS, name + '-' + width + '-' + suffix + '.png'),
        })
    }
    await inspect()
    await capture('entry')
    await button('批量删除').click()
    await page.getByRole('checkbox', { name: '全选当前筛选结果' }).click()
    assert.equal(await page.locator('.row-check[data-state=checked]').count(), 3)
    await page.getByRole('checkbox', { name: '选择 雪山与星轨 · 延时摄影' }).click()
    assert.equal(await page.locator('.row-check[data-state=checked]').count(), 2)
    assert.equal(
      await page.getByRole('checkbox', { name: '全选当前筛选结果' }).getAttribute('aria-checked'),
      'mixed',
    )
    await inspect()
    await capture('selected')
    await button('删除').click()
    const option = page.getByRole('checkbox', { name: '同时删除本地文件' })
    assert.equal(await option.isChecked(), false)
    await option.click()
    await button('删除记录和文件').waitFor()
    await inspect()
    await capture('dialog')
    await page.getByRole('dialog').getByRole('button', { name: '取消', exact: true }).click()
    await button('取消').click()
  }
  await checkBatch('queue')
  if (width === 1180) {
    await button('上下布局').click()
    await checkBatch('stack')
    await button('左右布局').click()
  }
  if (process.env.REELINK_SCREENSHOTS && width === 1180) {
    await page.screenshot({ path: resolve(process.env.REELINK_SCREENSHOTS, 'home.png') })
    await button('下载设置').click()
    await button('组件').click()
    await page.getByText('yt-dlp 已预热').waitFor()
    await page.screenshot({ path: resolve(process.env.REELINK_SCREENSHOTS, 'parts.png') })
  } else await button('下载设置').click()
  await button('外观').click()
  assert.equal(await page.locator('.theme-choice').count(), 2)
  const size = page.getByRole('slider', { name: '界面字号' })
  for (const theme of ['雾蓝', '深色石墨']) {
    await button(theme).click()
    await size.focus()
    await page.keyboard.press('Home')
    for (let n = 12; n <= 18; n++) {
      if (n > 12) await page.keyboard.press('ArrowRight')
      await page.evaluate(() => document.fonts.ready)
      const actual = await page.evaluate(() => {
        const rect = (selector) => document.querySelector(selector).getBoundingClientRect()
        const input = rect('.link-box'),
          action = rect('.primary-action')
        const clipped = [...document.querySelectorAll('.file-state span')]
          .filter((element) => {
            // scrollWidth is rounded to integers. A fraction of a pixel can trigger an ellipsis.
            const range = document.createRange()
            range.selectNodeContents(element)
            return range.getBoundingClientRect().width > element.getBoundingClientRect().width + 0.01
          })
          .map((e) => e.textContent)
        const overflow = [
          ...document.querySelectorAll(
            'html,body,#root,.studio,.desk,.board-head,.dialog-body,.appearance-panel,.nav-link',
          ),
        ].filter((e) => e.clientWidth && e.scrollWidth > e.clientWidth + 1)
        return {
          size: Number(document.documentElement.dataset.fontSize),
          theme: document.documentElement.dataset.theme,
          statuses: document.querySelectorAll('.file-state span').length,
          clipped,
          overflow: overflow.map((e) => e.tagName),
          sample: rect('.type-preview > div').bottom <= rect('.appearance-panel').bottom + 1,
          button:
            action.height >= 48 &&
            action.width >= 319 &&
            action.bottom <= innerHeight &&
            Math.abs(input.width - action.width) < 1,
        }
      })
      assert.deepEqual(
        actual,
        {
          size: n,
          theme: theme === '雾蓝' ? 'mist' : 'graphite',
          statuses: 5,
          clipped: [],
          overflow: [],
          sample: true,
          button: true,
        },
        JSON.stringify({ width, height, actual }),
      )
    }
  }
  await button('保存设置').click()
  await page.getByRole('dialog').waitFor({ state: 'hidden' })
  await page.reload()
  await seeReady()
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'graphite')
  assert.equal(await page.locator('html').getAttribute('data-font-size'), '18')
  await button('下载设置').click()
  await button('组件').click()
  await page.getByText('yt-dlp 已预热').waitFor()
  await button('移除 FFmpeg').click()
  await button('确认移除').waitFor()
  assert.equal(await page.locator('.parts').evaluate((p) => p.scrollWidth <= p.clientWidth), true)
  if (process.env.REELINK_SCREENSHOTS && width === 1180)
    await page.screenshot({ path: resolve(process.env.REELINK_SCREENSHOTS, 'components.png') })
  await button('外观').click()
  await button('恢复默认外观').click()
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'mist')
  await page.keyboard.press('Escape')
  await page.getByRole('dialog').waitFor({ state: 'hidden' })
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'graphite')
  await checkBatch('large')
  await button('历史记录').click()
  await checkBatch('history')
  const filter = page.getByRole('combobox', { name: '按状态筛选' })
  const before = await filter.boundingBox()
  await filter.click()
  await page.getByRole('listbox').waitFor()
  assert.deepEqual(await filter.boundingBox(), before)
  assert.equal(
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth === innerWidth &&
        document.documentElement.scrollHeight === innerHeight,
    ),
    true,
  )
  assert.deepEqual(errors, [])
  await page.close()
  console.log('PASS', width, height, scale)
}
try {
  for (const dimensions of [
    [790, 550, 1],
    [931, 550, 1.25],
    [1111, 560, 1],
    [1180, 758, 1.5],
    [1366, 720, 2],
  ])
    await exercise(...dimensions)
} finally {
  await browser.close()
}
