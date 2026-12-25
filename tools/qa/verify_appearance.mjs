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
    directory: 'D:/LiteSave/Downloads',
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
    path: status === 'completed' ? `D:/LiteSave/Downloads/demo-${index}.mp4` : '',
    createdAt: 1700000000,
    updatedAt: 1700000000,
    title: titles[index],
    author: 'LiteSave Studio',
    url: 'https://example.org/' + index,
    platform: 'web',
    thumbnail: '',
    duration: 96 + 13 * index,
    actualQuality: 1080,
  }))
  const phone = {
    enabled: false,
    host: '',
    addresses: ['192.168.10.22', '10.0.0.22'],
    port: 24682,
    devices: [],
  }
  window.isTauri = true
  window.__TAURI_INTERNALS__ = {
    metadata: { currentWindow: { label: 'main' }, currentWebview: { label: 'main' } },
    transformCallback: () => 1,
    unregisterCallback() {},
    async invoke(command, args) {
      if (command === 'plugin:window|is_maximized') return false
      if (command !== 'service') return 1
      if (args.action.startsWith('phone.')) {
        const op = args.action.slice(6)
        if (op === 'start') {
          phone.enabled = true
          phone.host = args.payload.host
          phone.port = args.payload.port
        }
        if (op === 'invite')
          phone.invitation = {
            code: 'test-invitation',
            seconds: 120,
            qr: { size: 20, path: 'M3 3h14v14h-14z' },
          }
        if (op === 'dismiss' || op === 'stop') {
          delete phone.invitation
          delete phone.pending
        }
        if (op === 'stop') phone.enabled = false
        if (op === 'approve') {
          phone.devices.push({ ...phone.pending, created: 1700000000 })
          delete phone.pending
        }
        if (op === 'analysis') phone.devices.find((d) => d.id === args.payload.id).ai = args.payload.enabled
        if (op === 'revoke') phone.devices = []
        if (op === 'status' && phone.invitation && window.simulatedScan) {
          delete phone.invitation
          phone.pending = { id: 'pair-1', label: 'Android 轻存', check: '042598', seconds: 89 }
        }
        return structuredClone(phone)
      }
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
  assert.equal(await page.title(), '轻存 · LiteSave')
  assert.equal(await page.locator('.brand-text strong').textContent(), '轻存')
  assert.equal(await page.locator('.brand-text span').textContent(), 'LiteSave')
  assert.equal(await page.locator('.sidebar').evaluate((el) => getComputedStyle(el).borderRightWidth), '0px')
  assert.equal(await page.locator('.window-controls button').count(), 3)
  assert.equal(await page.locator('.sidebar button[aria-label*="壁纸"]').count(), 0)
  const scope = page.getByRole('switch', { name: '全屏壁纸' })
  const canvas = page.locator('.wall-canvas')
  const openWall = async () => {
    await button('下载设置').click()
    await button('壁纸').click()
  }
  const saveSettings = async () => {
    await button('保存设置').click()
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
  }
  const checkWallpaperLayout = async () => {
    const clipped = await page.evaluate(() =>
      [
        ...document.querySelectorAll(
          '.prefs-tabs, .prefs-tabs button, .dialog-head, .wall-panel, .wall-grid, .wall-actions, .wall-optics, .wall-zone, .wall-optics label, .dialog-foot',
        ),
      ]
        .filter((node) => node.clientWidth && node.scrollWidth > node.clientWidth + 1)
        .map((node) => node.className || node.textContent),
    )
    assert.deepEqual(clipped, [], 'Wallpaper settings overflow at ' + width + 'px')
  }
  const captureWall = async (name) => {
    if (!process.env.REELINK_SCREENSHOTS || (width !== 1180 && width !== 790)) return
    await page.mouse.move(width - 165, 8)
    await page.screenshot({
      path: resolve(process.env.REELINK_SCREENSHOTS, name + '-' + width + '.png'),
      scale: 'css',
      animations: 'disabled',
    })
  }
  if (width === 1180) {
    await openWall()
    assert.equal(await scope.isChecked(), false)
    const chooser = page.waitForEvent('filechooser')
    await button('添加自定义壁纸').click()
    await (await chooser).setFiles(resolve(root, 'wallpapers/lake.webp'))
    const custom = page.locator('.wall-grid [aria-pressed=true] img[src^="blob:"]')
    await custom.evaluate((img) => img.decode())
    const slider = (name) => page.getByRole('slider', { name, exact: true })
    const blur = slider('左侧导航模糊度')
    const transparency = slider('左侧导航透明度')
    const workspaceBlur = slider('右侧工作区模糊度')
    const workspaceTint = slider('右侧工作区透明度')
    const card = slider('右侧卡片透明度')
    const values = async () =>
      Promise.all(
        [blur, transparency, workspaceBlur, workspaceTint, card].map(async (c) =>
          Number(await c.inputValue()),
        ),
      )
    await slider('模糊度').press('Home')
    await slider('透明度').press('End')
    const glass = (layer = page.locator('.sidebar')) =>
      layer.evaluate((node) => {
        const computed = getComputedStyle(node, '::before')
        return [computed.backdropFilter, computed.backgroundColor]
      })
    const [filter, tint] = await glass()
    assert.match(filter, /blur\(0px\)/)
    assert.match(tint, /, 0\)$/)
    await scope.click()
    const main = page.locator('main')
    assert.deepEqual(await glass(), [filter, tint])
    const initialRight = await glass(main)
    await blur.press('End')
    await transparency.press('Home')
    assert.deepEqual(await glass(main), initialRight)
    const left = await glass()
    await workspaceBlur.press('Home')
    await workspaceTint.press('End')
    assert.deepEqual(await glass(main), [filter, tint])
    assert.deepEqual(await glass(), left)
    const cardSurfaces = () =>
      page
        .locator('main .editor, main .task-row')
        .evaluateAll((nodes) =>
          nodes.map((el) => [getComputedStyle(el).backgroundColor, getComputedStyle(el).opacity]),
        )
    const opaqueDetails = () =>
      page
        .locator('main .editor label, main .task-row .clip-title, main .editor .primary-action')
        .evaluateAll((nodes) => nodes.map((el) => [getComputedStyle(el).color, getComputedStyle(el).opacity]))
    const textBefore = await opaqueDetails()
    await card.press('Home')
    const solid = await cardSurfaces()
    assert(solid.length > 1)
    await card.press('End')
    const seeThrough = await cardSurfaces()
    assert(
      solid.every(
        ([color, opacity], i) => color !== seeThrough[i][0] && opacity === '1' && seeThrough[i][1] === '1',
      ),
    )
    assert.deepEqual(await opaqueDetails(), textBefore)
    assert.deepEqual(await glass(), left)
    assert.deepEqual(await glass(main), [filter, tint])
    assert.deepEqual(await canvas.boundingBox(), { x: 0, y: 0, width, height })
    assert.equal(
      await page.locator('main').evaluate((node) => getComputedStyle(node).backgroundColor),
      'rgba(0, 0, 0, 0)',
    )
    await checkWallpaperLayout()
    await button('深色石墨').click()
    await blur.press('Home')
    await transparency.press('End')
    await workspaceBlur.press('End')
    await workspaceTint.press('Home')
    await card.press('Home')
    await saveSettings()
    await page.reload()
    await seeReady()
    await openWall()
    await custom.evaluate((img) => img.decode())
    assert.equal(await scope.isChecked(), true)
    assert.match(await canvas.evaluate((el) => el.style.backgroundImage), /blob:/)
    assert.deepEqual(await values(), [0, 100, 64, 0, 0])
    await button('恢复默认参数').click()
    await button('雾蓝').click()
    assert.deepEqual(await values(), [64, 0, 0, 100, 100])
    await button('恢复默认参数').click()
    await blur.press('PageUp')
    await transparency.press('PageDown')
    await workspaceBlur.press('Home')
    await workspaceBlur.press('ArrowRight')
    await workspaceTint.press('End')
    for (let i = 0; i < 3; i++) await workspaceTint.press('PageDown')
    await card.press('PageUp')
    const saved = await values()
    assert.deepEqual(saved.slice(1), [45, 1, 70, 26])
    await captureWall('custom-panel')
    await saveSettings()
    await captureWall('full-mist')
    await button('切换主题').click()
    await captureWall('full-graphite')
    await button('切换主题').click()
    await openWall()
    await button('移除自定义壁纸').click()
    await scope.click()
    await page.keyboard.press('Escape')
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
    await openWall()
    assert.equal(await scope.isChecked(), true)
    await custom.evaluate((img) => img.decode())
    assert.deepEqual(await values(), saved)
    await button('移除自定义壁纸').click()
    await page.locator('.wall-grid [aria-pressed=true] img[src$="forest.webp"]').waitFor()
    await scope.click()
    await button('恢复默认参数').click()
    await saveSettings()
    assert.equal(await canvas.count(), 0)
    assert.equal(
      await page.locator('main').evaluate((node) => getComputedStyle(node).backgroundColor),
      'rgb(255, 255, 255)',
    )
  }
  await page.evaluate(() => document.fonts.ready)
  const checkLayoutTypography = async () => {
    if (!(await button('上下布局').isVisible())) return
    const read = () =>
      page.evaluate(async () => {
        await document.fonts.ready
        const studio = document.querySelector('.studio')
        const split = studio.dataset.layout === 'split'
        const selectors = {
          heading: '.source-heading h1',
          site: '.source-heading .site',
          queue: '.board-head h2',
          count: '.board-head .count',
          filter: '.queue-filters button',
          links: '#links',
          paste: '.paste',
          parse: '.primary-action',
          label: '.editor .label',
          format: '.editor .select-button',
          path: '.editor .directory',
          checkbox: '.editor .check',
          title: '.task-row .clip-title',
          status: '.task-row .status',
          kind: split ? '.mobile-format' : '.task-main .file-kind span',
          quality: split ? '.mobile-format small' : '.task-main .file-kind small',
          bytes: split ? '.mobile-size' : '.task-main .file-size',
        }
        const result = {}
        for (const [name, selector] of Object.entries(selectors)) {
          const node = studio.querySelector(selector)
          if (!node?.getClientRects().length) throw new Error('Missing layout text: ' + selector)
          const style = getComputedStyle(node)
          result[name] = [
            style.fontFamily,
            style.fontSize,
            style.fontWeight,
            style.lineHeight,
            style.letterSpacing,
          ]
        }
        return result
      })
    const original = await read()
    await button('上下布局').click()
    assert.deepEqual(await read(), original, 'Rows must preserve text styles at width ' + width)
    await button('左右布局').click()
    assert.deepEqual(await read(), original, 'Switching back must preserve text styles at width ' + width)
  }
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
      if (name === 'history') {
        const overlap = await page.locator('.history-list .task-main').evaluateAll((rows) =>
          rows.some((row) => {
            const date = row.querySelector('.task-date').getBoundingClientRect()
            const format = row.querySelector('.file-kind').getBoundingClientRect()
            return format.width && date.right > format.left
          }),
        )
        assert.equal(overlap, false, 'History timestamp overlaps format at ' + width + 'px')
      }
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
  await checkLayoutTypography()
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
  await button('手机').click()
  const phoneToggle = page.getByRole('switch', { name: '手机连接' })
  // Match the synthetic phone in android/qa/interface.mjs for the illustrated guide.
  const capturePhone = async (step) => {
    if (process.env.REELINK_SCREENSHOTS && width === 1180)
      await page.getByRole('dialog').screenshot({
        path: resolve(process.env.REELINK_SCREENSHOTS, 'windows-' + step + '.png'),
        animations: 'disabled',
      })
  }
  await page.getByText('192.168.10.22', { exact: true }).first().waitFor()
  await capturePhone('network')
  await phoneToggle.click()
  await button('生成配对码').waitFor()
  await capturePhone('invite')
  await button('生成配对码').click()
  await page.getByRole('img', { name: '轻存配对二维码' }).waitFor()
  assert.equal(await page.locator('.phone-panel').evaluate((p) => p.scrollWidth <= p.clientWidth), true)
  await page.evaluate(() => {
    window.simulatedScan = true
  })
  await page.getByText('042598', { exact: true }).waitFor()
  await capturePhone('approve')
  await button('允许配对').click()
  await button('解除配对').waitFor()
  await capturePhone('access')
  await button('开启 AI').click()
  await button('确认授权').click()
  await button('关闭 AI').waitFor()
  assert.equal(await page.locator('.phone-panel').evaluate((p) => p.scrollWidth <= p.clientWidth), true)
  if (process.env.REELINK_SCREENSHOTS && width === 1180)
    await page.screenshot({ path: resolve(process.env.REELINK_SCREENSHOTS, 'desktop-pair.png') })
  await button('关闭 AI').click()
  await button('开启 AI').waitFor()
  await button('解除配对').click()
  await button('确认解绑').click()
  await page.getByText('暂无已配对的手机。', { exact: true }).waitFor()
  await phoneToggle.click()
  await button('刷新地址').waitFor()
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
            'html,body,#root,.studio,.desk,.board-head,.dialog-body,.appearance-panel,.nav-link,.window-bar,.quick-search,.prefs-tabs,.dialog-head,.source-heading',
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
  await button('壁纸').click()
  await button('星夜').click()
  await scope.click()
  await checkWallpaperLayout()
  assert.equal(await page.getByRole('slider').count(), 5)
  await captureWall('large-settings')
  await saveSettings()
  await page.reload()
  await seeReady()
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'graphite')
  assert.equal(await page.locator('html').getAttribute('data-font-size'), '18')
  assert.match(await canvas.evaluate((el) => el.style.backgroundImage), /stars.webp/)
  await captureWall('large-full')
  if (width === 790) {
    await button('展开侧栏').click()
    await page.locator('.sidebar[data-slim=false]').waitFor()
    assert.equal(
      await page.locator('.sidebar').evaluate((el) => getComputedStyle(el).backgroundImage),
      await canvas.evaluate((el) => getComputedStyle(el).backgroundImage),
    )
    await captureWall('compact-expanded')
    await button('收起侧栏').click()
  }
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
  await checkLayoutTypography()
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
