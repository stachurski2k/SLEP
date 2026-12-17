// Nagranie ekranu: Chromium w Xvfb klika aplikację według scen ze scenario.yaml, ffmpeg nagrywa
// każdą scenę do out/raw/<id>.mp4, a out/raw/timeline.json zapisuje długości scen, przybliżenia
// (prostokąty elementów w pikselach CSS 1920x1080) i fragmenty do przyspieszenia.
// Wymaga świeżego środowiska demo (docker compose down && up) i plików z prepare.py oraz narrate.py.
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { setTimeout as sleep } from 'node:timers/promises'
import { chromium } from 'playwright'
import YAML from 'yaml'

const APP = process.env.APP_URL ?? 'https://data-collection-frontend'
const W = 1920
const H = 1080
// Ekran jest większy niż układ strony, żeby przybliżenia zostały ostre.
const SCALE = 4 / 3
const DISPLAY = ':99'
// Musi się zgadzać z CAMERA_HOLD_START w prepare.py: tyle sekund zamrożonej pierwszej klatki.
const CAMERA_HOLD = 16
// Gesty w nagraniu 187 (klatki z DC): dzień 55-81, dobry 100-118.
const DZIEN = [55 / 30, 81 / 30]
const DOBRY = [100 / 30, 118 / 30]
const RECORD_SECONDS = 6 // gesty kończą się przed 5. sekundą
const RECORD_LEAD = 1 // sekunda zamrożonej klatki przed gestem w nagraniu
const DATASET = 'Zwroty grzecznościowe'
const ANNOTATOR = 'anotator@demo.pl'

const scenario = YAML.parse(readFileSync('scenario.yaml', 'utf8'))
const narration = JSON.parse(readFileSync('out/narration/index.json', 'utf8'))
mkdirSync('out/raw', { recursive: true })

// --- ekran i nagrywanie ------------------------------------------------------------
const xvfb = spawn('Xvfb', [DISPLAY, '-screen', '0', `${W * SCALE}x${H * SCALE}x24`, '-nocursor'], { stdio: 'ignore' })
await sleep(1000)

function startCapture(file) {
  const ff = spawn('ffmpeg', [
    // Kursor X stoi w miejscu (Playwright nie rusza myszą X), więc go nie rysujemy; widać kursor ze strony.
    '-y', '-v', 'error', '-stats', '-stats_period', '0.1', '-f', 'x11grab', '-draw_mouse', '0', '-framerate', '30',
    '-video_size', `${W * SCALE}x${H * SCALE}`, '-i', `${DISPLAY}.0`,
    '-c:v', 'libx264', '-preset', 'veryfast', '-tune', 'zerolatency', '-crf', '16', '-pix_fmt', 'yuv420p', file,
  ], { stdio: ['pipe', 'ignore', 'pipe'] })
  // Czas pierwszej klatki: chwila pierwszego raportu minus czas klatek, które już w nim są.
  const started = new Promise((resolve) => {
    ff.stderr.on('data', (d) => {
      const m = /frame=\s*(\d+)/.exec(String(d))
      if (m && Number(m[1]) > 0) resolve(Date.now() - (Number(m[1]) / 30) * 1000)
    })
  })
  const stop = () => new Promise((resolve) => { ff.on('close', resolve); ff.stdin.write('q') })
  return { started, stop }
}

// --- przeglądarka ----------------------------------------------------------------------
const browser = await chromium.launch({
  headless: false,
  env: { ...process.env, DISPLAY },
  args: [
    `--window-size=${W},${H}`, '--window-position=0,0', `--force-device-scale-factor=${SCALE}`,
    '--ignore-certificate-errors', '--disable-infobars', '--hide-scrollbars',
    '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
    '--use-file-for-fake-video-capture=/work/out/demo/camera.mjpeg',
    '--autoplay-policy=no-user-gesture-required',
  ],
})
const context = await browser.newContext({
  viewport: null, ignoreHTTPSErrors: true, locale: 'pl-PL', acceptDownloads: true })
await context.grantPermissions(['camera'], { origin: APP })
// Widoczny kursor (Xvfb rysuje bez kursora): kropka podąża za zdarzeniami myszy i pulsuje przy kliknięciu.
await context.addInitScript(() => {
  const css = `#demo-cursor{position:fixed;left:0;top:0;width:26px;height:26px;margin:-4px 0 0 -4px;
    z-index:2147483647;pointer-events:none;transition:transform .12s ease;
    background:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='26' height='26'><path d='M4 3l7 19 3-8 8-3z' fill='white' stroke='black' stroke-width='1.5' stroke-linejoin='round'/></svg>") no-repeat}
    #demo-cursor.down{transform:scale(.8)}
    .demo-ripple{position:fixed;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;
    border:3px solid #F59E0B;z-index:2147483646;pointer-events:none;animation:demo-ripple .5s ease-out forwards}
    @keyframes demo-ripple{from{transform:scale(.3);opacity:1}to{transform:scale(1.2);opacity:0}}`
  const install = () => {
    if (document.getElementById('demo-cursor')) return
    const style = document.createElement('style'); style.textContent = css; document.head.append(style)
    const c = document.createElement('div'); c.id = 'demo-cursor'; document.body.append(c)
    const at = JSON.parse(sessionStorage.getItem('demo-cursor') ?? '[960,540]')
    c.style.left = `${at[0]}px`; c.style.top = `${at[1]}px`
    addEventListener('mousemove', (e) => {
      c.style.left = `${e.clientX}px`; c.style.top = `${e.clientY}px`
      sessionStorage.setItem('demo-cursor', JSON.stringify([e.clientX, e.clientY]))
    }, true)
    addEventListener('mousedown', (e) => {
      c.classList.add('down')
      const r = document.createElement('div'); r.className = 'demo-ripple'
      r.style.left = `${e.clientX}px`; r.style.top = `${e.clientY}px`; document.body.append(r)
      setTimeout(() => r.remove(), 600)
    }, true)
    addEventListener('mouseup', () => c.classList.remove('down'), true)
  }
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', install)
  else install()
})
const page = await context.newPage()
// Okno na pełny ekran, bez kart i paska adresu (--kiosk nie działa na oknach otwieranych przez Playwright).
{
  const cdp = await context.newCDPSession(page)
  const { windowId } = await cdp.send('Browser.getWindowForTarget')
  await cdp.send('Browser.setWindowBounds', { windowId, bounds: { windowState: 'fullscreen' } })
  await sleep(1000)
}
page.setDefaultTimeout(30_000)

// --- pomocnicze akcje „jak człowiek” ----------------------------------------------------
let mouse = [W / 2, H / 2]
let events = []
let sceneStart = 0
const now = () => (Date.now() - sceneStart) / 1000
// Czas w gotowym filmie: bez sekund zaoszczędzonych przez przyspieszone fragmenty.
let saved = 0
const filmNow = () => now() - saved

// Lektor: kolejne zdanie sceny startuje teraz, ale nie wcześniej, niż skończy się poprzednie.
// Potem skrypt czeka `lead` s (pierwsze słowa), żeby widz usłyszał, co się stanie, zanim to zobaczy.
const SAY_LEAD = 1.2
let sentences = []
let spoken = 0
let speechEnds = 0 // czas filmu
async function waitSpeech() {
  while (filmNow() < speechEnds) await sleep(50)
}
async function say({ lead = SAY_LEAD } = {}) {
  if (spoken >= sentences.length) { console.warn('  say(): brak zdania w scenariuszu'); return }
  await waitSpeech()
  const sentence = sentences[spoken++]
  events.push({ t: now(), type: 'say', n: spoken - 1 })
  speechEnds = filmNow() + sentence.duration + 0.3
  if (lead) await sleep(lead * 1000)
}

// Ruch kursora trwa z góry ustalony czas: gdy komputer jest zajęty, kursor przeskakuje kroki, a nie zwalnia.
async function moveTo(locator) {
  await locator.scrollIntoViewIfNeeded()
  const b = await locator.boundingBox()
  const target = [b.x + b.width / 2, b.y + b.height / 2]
  const from = mouse
  const ms = Math.min(700, 250 + Math.hypot(target[0] - from[0], target[1] - from[1]) * 0.4)
  const t0 = Date.now()
  for (let p = 0; p < 1; p = Math.min(1, (Date.now() - t0) / ms)) {
    const e = p < 0.5 ? 2 * p * p : 1 - (2 - 2 * p) ** 2 / 2
    await page.mouse.move(from[0] + (target[0] - from[0]) * e, from[1] + (target[1] - from[1]) * e)
    await sleep(15)
  }
  await page.mouse.move(target[0], target[1])
  mouse = target
  await sleep(150)
}
async function click(locator) {
  await moveTo(locator)
  await page.mouse.down()
  events.push({ t: now(), type: 'click' }) // do sprawdzania zgrania: w tej chwili nagranie pokazuje pierścień
  await sleep(70); await page.mouse.up()
  await sleep(400)
}
async function type(locator, text, { clear = false } = {}) {
  await click(locator)
  if (clear) { await page.keyboard.press('Control+A'); await page.keyboard.press('Delete') }
  await locator.pressSequentially(text, { delay: 55 })
  await sleep(250)
}
async function select(locator, value) {
  await moveTo(locator)
  await locator.selectOption(value)
  await sleep(500)
}
const blur = () => page.evaluate(() => document.activeElement?.blur())

// Prostokąt elementu, gdy przestanie się zmieniać (animacje, doczytywanie treści).
async function stableBox(locator) {
  let b = await locator.boundingBox()
  for (let i = 0; i < 20; i++) {
    await sleep(150)
    const next = await locator.boundingBox()
    if (['x', 'y', 'width', 'height'].every((k) => Math.abs(next[k] - b[k]) < 1)) return next
    b = next
  }
  return b
}
// Przybliżenie na element (margines w px CSS); zoom(null) wraca do całego ekranu.
// Poprzednie przybliżenie trwa co najmniej ZOOM_MIN s, żeby widz zdążył je zobaczyć.
const ZOOM_MIN = 2.5
let lastZoom = -Infinity
async function zoom(locator, { pad = 40, hold = 0 } = {}) {
  const wait = lastZoom + ZOOM_MIN - now()
  if (wait > 0) await sleep(wait * 1000)
  const b = locator ? await stableBox(locator) : null
  lastZoom = now()
  events.push({ t: lastZoom, type: 'zoom', box: b && { x: b.x - pad, y: b.y - pad, w: b.width + 2 * pad, h: b.height + 2 * pad } })
  if (hold) await sleep(hold * 1000)
}
// Fragment czekania na zadanie w tle: w filmie przyspieszony.
async function fast(fn, rate = 8) {
  await waitSpeech() // lektor nie gra na przyspieszonym fragmencie
  const from = now()
  await fn()
  const until = now()
  events.push({ t: from, type: 'fast', until, rate })
  saved += (until - from) * (1 - 1 / rate)
}
const nav = (name) => page.getByRole('complementary', { name: 'Primary' }).getByRole('link', { name })

// --- sceny ------------------------------------------------------------------------------------
let cameraOpenedAt = 0
const scenes = {
  async login() {
    const form = page.locator('form')
    await say()
    await zoom(form, { pad: 60 })
    await sleep(1500)
    await say()
    await click(page.getByRole('button', { name: 'Create account', exact: true }).first())
    await type(page.getByLabel('Email'), ANNOTATOR)
    await type(page.getByLabel('Password', { exact: true }), 'demo123')
    await type(page.getByLabel('Confirm password'), 'demo123')
    await click(form.locator('button[type="submit"]'))
    await nav('Video editor').waitFor()
    await zoom(null)
    await sleep(1500)
    await zoom(page.getByRole('complementary', { name: 'Primary' }), { pad: 20, hold: 2 })
    await zoom(null)
    await click(page.getByRole('button', { name: 'Log out' }))
    await zoom(form, { pad: 60 })
    await click(page.getByRole('button', { name: 'Log in', exact: true }).first())
    await type(page.getByLabel('Email'), 'admin@admin.pl')
    await type(page.getByLabel('Password', { exact: true }), 'admin')
    await click(form.locator('button[type="submit"]'))
    await nav('Users').waitFor()
    await zoom(null)
    await sleep(800)
    await say()
    await zoom(page.getByRole('complementary', { name: 'Primary' }), { pad: 20, hold: 2 })
    await zoom(null)
  },

  async datasets() {
    await say()
    await click(nav('Dataset Manager'))
    await sleep(2000)
    await say()
    await click(page.getByRole('button', { name: 'Import Dataset' }))
    const dlg = page.getByRole('dialog', { name: 'Import Dataset' })
    await sleep(800)
    // Po wyborze pliku panel się rozwija; przybliżamy dopiero na rozwinięty.
    await dlg.locator('input[type="file"]').setInputFiles('out/demo/zwroty.zip')
    await zoom(dlg, { pad: 30 })
    await sleep(1200)
    await type(dlg.getByLabel('Dataset name'), DATASET, { clear: true })
    await type(dlg.getByLabel('Description'), 'Pięć podstawowych zwrotów grzecznościowych')
    await click(dlg.getByRole('button', { name: 'Start Import' }))
    await dlg.waitFor({ state: 'detached' })
    const jobs = page.locator('section', { has: page.getByRole('heading', { name: 'Unfinished Dataset Imports' }) })
    await zoom(jobs, { pad: 20 })
    await say({ lead: 0 })
    await fast(() => page.getByText('Every dataset import has finished.').waitFor({ timeout: 300_000 }))
    await sleep(800)
    await zoom(null)
    await sleep(1000)
  },

  async videos() {
    await click(page.getByRole('button', { name: `Open dataset ${DATASET}` }))
    const stats = page.getByRole('region', { name: 'Dataset statistics' })
    await stats.waitFor()
    await sleep(800)
    await say()
    await zoom(stats, { pad: 20, hold: 3.5 })
    await zoom(null)
    await click(page.getByRole('button', { name: /^Select video dziekuje/ }))
    const details = page.getByRole('complementary', { name: 'Selected video details' })
    await zoom(details, { pad: 30 })
    await say()
    await details.locator('video').evaluate((v) => { v.muted = true; return v.play() })
    await sleep(4500)
    await zoom(null)
  },

  async classes() {
    await click(nav('Gesture Class'))
    await sleep(600)
    const table = page.getByRole('heading', { name: 'Gesture classes' }).locator('xpath=ancestor::*[.//table][1]')
    await say()
    await zoom(table, { pad: 20, hold: 2 })
    await say()
    for (const name of ['dzień', 'dobry']) {
      await click(page.getByRole('button', { name: 'Add Gesture Class' }))
      const dlg = page.getByRole('dialog', { name: 'Add Gesture Class' })
      await zoom(dlg, { pad: 40 })
      await type(dlg.getByLabel('Name'), name)
      await click(dlg.getByRole('button', { name: 'Submit' }))
      await dlg.waitFor({ state: 'detached' })
      await zoom(table, { pad: 20 })
      await sleep(700)
    }
    await sleep(1000)
    await zoom(null)
  },

  async record() {
    await click(nav('Dataset Manager'))
    await click(page.getByRole('button', { name: `Open dataset ${DATASET}` }))
    await click(page.getByRole('button', { name: 'Record Video' }))
    await page.getByText('Starting camera...').waitFor({ state: 'detached' })
    cameraOpenedAt = Date.now()
    await say()
    await sleep(1500)
    const settings = page.getByRole('complementary', { name: 'Recording settings' })
    await zoom(settings, { pad: 30 })
    await say()
    await select(settings.getByLabel('Gesture class'), { label: 'dzień' })
    await select(settings.getByLabel('Gesture type'), { label: 'Dynamic' })
    // Odliczanie zostaje domyślne (3 s). Pole liczbowe po wyczyszczeniu wstawia minimum,
    // więc starą wartość zaznaczamy i nadpisujemy.
    const durationField = settings.getByLabel('Duration (s)')
    await click(durationField)
    await page.keyboard.press('Control+A')
    await page.keyboard.type(String(RECORD_SECONDS), { delay: 55 })
    await sleep(400)
    await zoom(null)
    const recordButton = page.getByRole('button', { name: 'Record' })
    await moveTo(recordButton)
    // Nagranie (po 3 s odliczania) ma się zacząć RECORD_LEAD s przed końcem zamrożonej klatki.
    const clickAt = cameraOpenedAt + (CAMERA_HOLD - RECORD_LEAD - 3) * 1000
    if (Date.now() > clickAt) console.warn('record: ustawienia trwały za długo, gest przesunie się w nagraniu')
    await sleep(Math.max(0, clickAt - Date.now()))
    await page.mouse.down(); await sleep(70); await page.mouse.up()
    const accept = page.getByRole('button', { name: 'Accept' })
    await accept.waitFor({ timeout: (RECORD_SECONDS + 15) * 1000 })
    await sleep(800)
    // Przycięcie do znaku „dzień” uchwytami na osi przeglądu.
    const slider = page.getByRole('slider', { name: 'Playhead' })
    const track = await slider.boundingBox()
    const duration = Number((await page.getByText(/^\d+\.\d\d \/ \d+\.\d\d s$/).textContent()).split('/')[1].replace('s', ''))
    const xAt = (sec) => track.x + (track.width * sec) / duration
    const [start, end] = [RECORD_LEAD + DZIEN[0] - 0.25, RECORD_LEAD + DZIEN[1] + 0.25]
    await zoom(slider.locator('xpath=../..'), { pad: 30 })
    await say()
    for (const [title, sec] of [['Drag to set clip start', start], ['Drag to set clip end', end]]) {
      await moveTo(page.getByTitle(title))
      await page.mouse.down()
      await page.mouse.move(xAt(sec), mouse[1], { steps: 25 })
      mouse = [xAt(sec), mouse[1]]
      await page.mouse.up()
      await sleep(600)
    }
    await zoom(null)
    await click(page.getByRole('button', { name: /^(Play|Pause)$/ }))
    await sleep(2500)
    await click(accept)
    await page.getByText(/^Saved .* after processing\.$/).waitFor()
    await sleep(1500)
  },

  async processing() {
    await click(page.getByRole('button', { name: 'Back to Dataset' }))
    const jobs = page.locator('div', { has: page.getByRole('heading', { name: 'Unfinished Imports' }) }).last()
    await jobs.waitFor()
    // Kolejka jest pod tabelą: widoczne przewinięcie w dół.
    for (let i = 0; i < 8; i++) { await page.mouse.wheel(0, 150); await sleep(60) }
    await jobs.scrollIntoViewIfNeeded()
    await sleep(600)
    await zoom(jobs, { pad: 20 })
    await say({ lead: 0 })
    await say({ lead: 0 })
    await fast(() => page.getByText('Every import into this dataset has finished.').waitFor({ timeout: 300_000 }))
    const row = page.getByRole('button', { name: /^Select video dzień_/ })
    await row.waitFor()
    // Punkty liczą się w osobnym zadaniu: czekamy, aż zniknie plakietka stanu.
    await fast(() => row.getByText(/^(Queued|Recomputing)$/).waitFor({ state: 'detached', timeout: 300_000 }))
    await zoom(null)
    await sleep(800)
    await click(row)
    await sleep(1000)
  },

  async editor() {
    await click(page.getByRole('button', { name: 'Open in Editor', exact: true }))
    const play = page.getByRole('button', { name: 'Play video' })
    await play.and(page.locator(':enabled')).waitFor()
    await page.getByText('Landmarks', { exact: true }).waitFor({ timeout: 60_000 }).catch(() => {})
    const stage = page.locator('main video').locator('xpath=..')
    await zoom(stage, { pad: 20 })
    await say()
    await click(play)
    await sleep(5000)
    await click(page.getByRole('button', { name: 'Pause video' }))
    await zoom(null)
    const clips = page.locator('aside', { has: page.getByRole('heading', { name: 'Clips', exact: true }) })
    await zoom(clips, { pad: 20 })
    await say()
    // Klip „dzień” z nagrywania: przejście na jego początek, potem klatka po klatce do „dobry”.
    await click(clips.getByRole('button', { name: /^Toggle clip \d+ and go to its start$/ }).first())
    await zoom(null)
    await blur()
    const position = page.getByText(/· frame \d+$/)
    const seconds = async () => {
      const [h, m, s] = (await position.textContent()).split(' ')[0].split(':')
      return Number(h) * 3600 + Number(m) * 60 + Number(s)
    }
    const timeline = page.getByRole('slider', { name: 'Timeline zoom' }).locator('xpath=../..')
    await zoom(timeline, { pad: 20 })
    await say()
    const stepTo = async (sec) => {
      while ((await seconds()) < sec) { await page.keyboard.press('d'); await sleep(35) }
    }
    await stepTo(RECORD_LEAD + DOBRY[0] - 0.1)
    await page.keyboard.press('q'); await sleep(700)
    await stepTo(RECORD_LEAD + DOBRY[1] + 0.1)
    await page.keyboard.press('e'); await sleep(700)
    await zoom(null)
    const form = page.locator('section', { has: page.getByLabel('Gesture Class') }).last()
    await zoom(form, { pad: 20 })
    await say()
    await select(page.getByLabel('Gesture Class'), { label: 'dobry' })
    await select(page.getByLabel('Gesture Type'), { label: 'Dynamic' })
    await click(page.getByRole('button', { name: 'Save', exact: true }))
    await page.getByText('Clip saved').waitFor()
    await page.mouse.wheel(0, -2000)
    await sleep(800)
    await zoom(clips, { pad: 20, hold: 3 })
    await zoom(null)
  },

  async export() {
    await click(nav('Dataset Manager'))
    await click(page.getByRole('button', { name: `Open dataset ${DATASET}` }))
    const format = page.getByRole('combobox', { name: 'Export format' })
    await zoom(format.locator('xpath=..'), { pad: 80 })
    await say()
    await sleep(1500)
    await say()
    await select(format, 'raw')
    await sleep(800)
    await select(format, 'training')
    await click(page.getByRole('button', { name: 'Export Dataset' }))
    await click(page.getByRole('button', { name: 'View exports' }))
    await zoom(null)
    const row = page.getByRole('row').filter({ hasText: DATASET }).first()
    await row.waitFor()
    await zoom(row, { pad: 20 })
    await fast(() => row.getByText('Done', { exact: true }).waitFor({ timeout: 300_000 }))
    await say()
    const download = row.getByRole('button', { name: /^Download export/ })
    // Kliknięcie bez prawdziwego pobierania: Chrome pokazałby pasek pobierania na górze ekranu.
    await page.route('**/slep-bucket/**', (route) => route.fulfill({ status: 204 }))
    await click(download)
    await page.unroute('**/slep-bucket/**')
    await sleep(1500)
    await zoom(null)
  },

  async users() {
    await click(nav('Users'))
    await sleep(800)
    const role = page.getByRole('combobox', { name: `Role of ${ANNOTATOR}` })
    await zoom(page.getByRole('row').filter({ hasText: ANNOTATOR }), { pad: 30 })
    await say()
    await select(role, 'admin')
    await sleep(2000)
    await zoom(null)
  },
}

// --- przebieg -----------------------------------------------------------------------------------
// Pasek postępu w stylu tqdm: |█████░░░░░| 4/9 [02:10<01:40] editor
const runStart = Date.now()
const screens = scenario.scenes.filter((s) => s.kind !== 'title')
const mmss = (ms) => `${String(Math.floor(ms / 60000)).padStart(2, '0')}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
function progress(done, label) {
  const width = 30
  const fill = Math.round((width * done) / screens.length)
  const spent = Date.now() - runStart
  const eta = done ? (spent / done) * (screens.length - done) : 0
  console.log(`|${'█'.repeat(fill)}${'░'.repeat(width - fill)}| ${done}/${screens.length} [${mmss(spent)}<${done ? mmss(eta) : '?'}] ${label}`)
}

await page.goto(APP)
await page.locator('form').waitFor()
console.log('widok', await page.evaluate(() => [innerWidth, innerHeight, devicePixelRatio]))
const timeline = { width: W, height: H, scenes: [] }
for (const scene of scenario.scenes) {
  if (scene.kind === 'title') { timeline.scenes.push({ id: scene.id, kind: 'title' }); continue }
  const file = `out/raw/${scene.id}.mp4`
  const capture = startCapture(file)
  sceneStart = await capture.started
  events = []
  saved = 0
  sentences = narration[scene.id]
  spoken = 0
  speechEnds = 0
  lastZoom = -Infinity
  await sleep(600)
  progress(screens.indexOf(scene), scene.id)
  try {
    await scenes[scene.id]()
  } catch (error) {
    // Zrzut ekranu i domknięty plik nagrania ułatwiają znalezienie przyczyny.
    await page.screenshot({ path: 'out/raw/error.png' }).catch(() => {})
    await capture.stop()
    await browser.close()
    xvfb.kill()
    throw error
  }
  // Zdania bez say() lektor czyta na końcu; scena trwa jeszcze chwilę po ostatnim zdaniu.
  while (spoken < sentences.length) await say({ lead: 0 })
  await waitSpeech()
  await sleep(900)
  const duration = now()
  await capture.stop()
  timeline.scenes.push({ id: scene.id, file: `raw/${scene.id}.mp4`, duration, events })
  console.log(`  ${duration.toFixed(1)} s, ${events.length} zdarzeń`)
}
writeFileSync('out/raw/timeline.json', JSON.stringify(timeline, null, 2))
await browser.close()
xvfb.kill()
progress(screens.length, 'gotowe: out/raw/timeline.json')
