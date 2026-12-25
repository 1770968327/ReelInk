// The wizard is native. This build-only script renders the original vector panel
// to a top-down DIB, so there is no browser, font install or image decoder at setup time.
import { readFileSync, existsSync, writeFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { chromium } from 'playwright-core'
import { Download, ArrowLeftRight, Sparkles } from 'lucide-react'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'

const folder = import.meta.dirname
const output = resolve(folder, '../target/installer')
mkdirSync(output, { recursive: true })
const brand = resolve(folder, '../../public/reelink')
const logo = readFileSync(resolve(brand, 'brand/mist.svg'), 'utf8').replace(
  'width="1024" height="1024"',
  'x="26" y="29" width="45" height="45"',
)
const type = (family, file) =>
  `@font-face { font-family:${family}; src:url(data:font/woff2;base64,${readFileSync(resolve(brand, 'fonts/' + file + '.woff2')).toString('base64')}) }`
let seed = 287
function random() {
  seed = (seed * 16807) % 2147483647
  return seed / 2147483647
}
function pines(x1, y1, x2, y2, count, max, color) {
  return Array.from({ length: count }, (_, i) => {
    const t = (i + random()) / count
    const x = x1 + t * (x2 - x1)
    const y = y1 + t * (y2 - y1)
    const h = max * (0.25 + random() * 0.75)
    return `<path fill="${color}" transform="translate(${x.toFixed(2)} ${y.toFixed(2)}) scale(${(h / 100).toFixed(3)})" d="M0 -100 L8 -69 4 -70 13 -51 7 -53 17 -29 11 -31 22 -7 3 -9 2 6 -3 6 -3 -9 -21 -5 -10 -30 -17 -28 -7 -53 -12 -50 -4 -70 -7 -68Z"/>`
  }).join('')
}
const glitter = Array.from({ length: 115 }, () => {
  const y = random()
  const x = (random() - 0.5) * (27 + y * 122) + 148
  return `<path d="M${x.toFixed(1)} ${(274 + y * 107).toFixed(1)} h${(random() * 15 + 1).toFixed(1)}" stroke="white" stroke-linecap="round" opacity="${(0.15 + random() * 0.75).toFixed(2)}"/>`
}).join('')
const scene = `<svg xmlns="http://www.w3.org/2000/svg" width="496" height="848" viewBox="0 0 248 424">
<style>${type('Round', 'rounded-heading')}${type('Latin', 'rounded-latin')}</style>
<defs>
  <linearGradient id="sky" x2="0" y2="1">
    <stop stop-color="#f4f9ff"/><stop offset=".32" stop-color="#badbff"/><stop offset=".61" stop-color="#92c5ff"/><stop offset=".94" stop-color="#fff7ef"/>
  </linearGradient>
  <radialGradient id="halo"><stop stop-color="#fff9dc" stop-opacity=".94"/><stop offset="1" stop-color="#fff5ec" stop-opacity="0"/></radialGradient>
  <linearGradient id="mountain" x2=".18" y2="1">
    <stop stop-color="#73a7f6"/><stop offset="1" stop-color="#cbe7ff"/>
  </linearGradient>
  <linearGradient id="water" x2="0" y2="1">
    <stop stop-color="#f4fbff"/><stop offset=".14" stop-color="#aedcff"/><stop offset=".88" stop-color="#4286ec"/>
  </linearGradient>
  <linearGradient id="coast" x1=".5" y1="1" x2="1" y2="0"><stop stop-color="#1b409e"/><stop offset="1" stop-color="#367ded"/></linearGradient>
</defs>
<rect width="248" height="293" fill="url(#sky)"/>
<circle cx="155" cy="177" r="91" fill="url(#halo)"/>
<circle cx="155" cy="177" r="23" fill="#fffdf4"/>
<path fill="#fff" opacity=".65" d="M0 149 Q14 147 22 150 Q38 137 55 153 L80 156 0 158Z M173 135 L190 132 Q199 125 210 128 Q222 115 249 116 L249 135Z M86 188 L120 184 142 185 158 188Z"/>
<g fill="none" stroke="#426bb0" stroke-linecap="round" stroke-linejoin="round">
  <path d="M60 132q5 -1 8 3 q1 -5 7 -6 M85 121 q4 0 6 2 q1 -3 5 -4 M87 144 q3 0 5 2 q1 -3 4 -3"/>
</g>
<path fill="#bad9fd" d="M0 210 L34 206 44 211 62 205 73 207 95 192 104 196 117 192 132 209 143 206 166 221 176 208 214 189 248 184 V278 H0Z"/>
<path fill="url(#mountain)" d="M0 201 L18 190 30 193 48 171 55 174 65 166 84 191 91 195 110 216 117 213 151 238 168 223 177 224 202 195 212 194 245 156 252 160 V279 H0Z"/>
<path fill="#ecf6ff" d="M21 204 L48 171 55 174 65 166 84 191 91 195 110 216 87 202 81 196 74 195 67 183 65 194 60 181 53 187 50 179 42 193 39 190Z M166 237 L202 195 212 194 245 156 219 203 212 199 207 214 201 204 185 227 183 222Z"/>
<path fill="#679ee9" d="M0 199 L15 208 29 207 67 225 77 227 116 245 139 250 176 266 H0Z"/>
<path fill="#80afee" d="M248 192 L227 207 212 212 195 230 175 236 150 249 123 253 92 270 248 270Z"/>
<path fill="#4985e2" d="M248 222 L198 245 164 254 144 263 98 272 248 270Z"/>
${pines(164, 256, 251, 223, 88, 12, '#4985e2')}
<path fill="#386fd1" d="M0 220 L42 244 95 263 113 271 0 272Z"/>
${pines(-5, 221, 44, 247, 52, 24, '#386fd1')}
${pines(42, 245, 98, 266, 46, 13, '#386fd1')}
<rect y="270" width="248" height="154" fill="url(#water)"/>
<path fill="#69a2ee" opacity=".33" d="M0 271 L109 271 77 279 98 281 57 285 87 290 0 309Z M248 271 L116 271 184 279 167 281 231 297 248 302Z"/>
<path fill="#3476da" d="M248 250 L185 266 146 270 248 272Z"/>
${pines(179, 268, 252, 251, 70, 13, '#3476da')}
${glitter}
<g stroke="#e1f8ff" stroke-linecap="round"><path d="M19 295h24 M56 295h9 M128 315h15 M120 324h69 M28 325h16 M46 342h34 M57 352h16 M216 324h21 M134 374h30 M97 359h17"/></g>
<path fill="#1b52bc" d="M0 266 L38 282 78 290 51 292 0 291Z"/>
${pines(-4, 269, 44, 286, 36, 38, '#1b52bc')}
<g transform="translate(98 321)">
  <path fill="#e8f7ff" opacity=".65" d="M-9 5 L20 5 7 7 13 9 -6 11 5 13 0 23 -4 12 -9 13 -6 8Z"/>
  <path fill="#2854ad" d="M-12 -1 H18 L12 4 H-6Z"/>
  <path fill="#fff" d="M1 -37 V-3 H-13 Q-6 -12 1 -37Z M4 -30 L18 -3 H4Z"/>
  <path stroke="#4578c6" stroke-width=".8" d="M2.5 -40v39"/>
  <path fill="#ff7855" d="M2 -40 V-35 L-7 -38Z"/>
</g>
<path fill="url(#coast)" d="M248 301 L225 313 195 331 168 338 134 346 187 350 248 347Z"/>
${pines(185, 336, 248, 306, 42, 36, '#2e68ce')}
<path fill="#2056bb" d="M248 318 L225 328 189 342 150 346 249 347Z"/>
<path fill="#2355b1" d="M0 352 L51 379 92 393 128 402 163 426 H0Z"/>
${pines(0, 362, 65, 389, 35, 48, '#2355b1')}
${pines(53, 385, 119, 406, 34, 25, '#2355b1')}
<path fill="#174396" d="M248 372 L186 396 141 404 92 425 H250Z"/>
${pines(152, 406, 247, 377, 48, 36, '#174396')}
${pines(-7, 384, 69, 413, 23, 82, '#143b8b')}
<path fill="#143b8b" d="M0 368 L47 398 127 423 163 425 H0Z"/>
${pines(212, 416, 252, 384, 14, 94, '#103678')}
<path fill="#103678" d="M248 385 L198 415 160 425 H249Z"/>
${logo}
<text x="81" y="51" fill="#102544" font-size="23" font-family="Round" letter-spacing="2">轻存</text>
<text x="82" y="70" fill="#415e8f" font-size="13.5" font-family="Latin" font-weight="750">LiteSave</text>
</svg>`

const icons = [Download, ArrowLeftRight, Sparkles]
  .map(
    (icon, i) =>
      `<g transform="translate(0 ${i * 40})"><rect width="40" height="40" rx="12" fill="#eef4ff"/><g transform="translate(10 10)">${renderToStaticMarkup(createElement(icon, { size: 20, strokeWidth: 1.9, color: '#245fe9' }))}</g></g>`,
  )
  .join('')
const edge = [
  process.env.CHROMIUM_PATH,
  ...[process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA]
    .filter(Boolean)
    .flatMap((dir) =>
      ['Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'].map((file) =>
        resolve(dir, file),
      ),
    ),
].find((p) => p && existsSync(p))
const browser = await chromium.launch({
  executablePath: edge,
  headless: true,
  args: ['--disable-background-networking'],
})
try {
  const page = await browser.newPage()
  for (const [file, svg] of [
    ['lake', scene],
    [
      'features',
      `<svg xmlns="http://www.w3.org/2000/svg" width="120" height="360" viewBox="0 0 40 120">${icons}</svg>`,
    ],
  ]) {
    const bytes = await page.evaluate(async (markup) => {
      const img = new Image()
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(markup)
      await img.decode()
      const { width, height } = img
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      ctx.fillStyle = 'white'
      ctx.fillRect(0, 0, width, height)
      ctx.drawImage(img, 0, 0)
      const data = ctx.getImageData(0, 0, width, height).data
      let bgr = ''
      for (let i = 0; i < data.length; i += 4) bgr += String.fromCharCode(data[i + 2], data[i + 1], data[i])
      return btoa(bgr)
    }, svg)
    writeFileSync(resolve(output, file + '.bgr'), Buffer.from(bytes, 'base64'))
  }
} finally {
  await browser.close()
}
