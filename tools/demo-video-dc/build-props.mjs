// Łączy scenariusz, lektora i oś nagrania w out/props.json dla Remotion: klatki scen,
// odcinki z przyspieszeniem, przybliżenia i napisy w czasie filmu.
import { copyFileSync, readFileSync, writeFileSync } from 'node:fs'
import YAML from 'yaml'

const FPS = 30
const NARRATION_DELAY = 0.5 // na planszach lektor zaczyna pół sekundy po wejściu
const GAP = 0.3 // przerwa między zdaniami na planszach
const TITLE_TAIL = 1.5

const scenario = YAML.parse(readFileSync('scenario.yaml', 'utf8'))
const narration = JSON.parse(readFileSync('out/narration/index.json', 'utf8'))
const timeline = JSON.parse(readFileSync('out/raw/timeline.json', 'utf8'))
copyFileSync('assets/music.mp3', 'out/music.mp3')

const byId = Object.fromEntries(timeline.scenes.map((s) => [s.id, s]))
const screens = scenario.scenes.filter((s) => s.kind !== 'title')
let at = 0
const scenes = scenario.scenes.map((scene) => {
  const voice = narration[scene.id]
  const rec = byId[scene.id]
  let segments = []
  let duration
  if (scene.kind === 'title') {
    duration = NARRATION_DELAY + voice.reduce((sum, v) => sum + v.duration + GAP, 0) + TITLE_TAIL
  } else {
    // Odcinki nagrania: zwykłe 1x i przyspieszone z zdarzeń „fast”.
    const fast = rec.events.filter((e) => e.type === 'fast').sort((a, b) => a.t - b.t)
    let t = 0
    for (const f of fast) {
      if (f.t > t) segments.push({ from: t, to: f.t, rate: 1 })
      segments.push({ from: f.t, to: f.until, rate: f.rate })
      t = f.until
    }
    segments.push({ from: t, to: rec.duration, rate: 1 })
    segments = segments.filter((s) => s.to - s.from > 0.05)
    duration = segments.reduce((sum, s) => sum + (s.to - s.from) / s.rate, 0)
  }
  // Czas nagrania -> czas sceny w filmie.
  const outTime = (src) => {
    let out = 0
    for (const s of segments) {
      if (src <= s.from) break
      out += (Math.min(src, s.to) - s.from) / s.rate
    }
    return out
  }
  let outAt = 0
  const outSegments = segments.map((s) => {
    const len = (s.to - s.from) / s.rate
    const seg = { start: Math.round(outAt * FPS), frames: Math.round(len * FPS), srcFrom: Math.round(s.from * FPS), rate: s.rate }
    outAt += len
    return seg
  })
  const frames = Math.round(duration * FPS)
  const result = {
    id: scene.id,
    kind: scene.kind ?? 'screen',
    title: scene.title,
    subtitle: scene.subtitle ?? null,
    step: scene.kind === 'title' ? null : screens.indexOf(scene) + 1,
    steps: screens.length,
    from: Math.round(at * FPS),
    frames,
    video: rec?.file ?? null,
    segments: outSegments,
    zooms: (rec?.events ?? []).filter((e) => e.type === 'zoom').map((e) => ({ frame: Math.round(outTime(e.t) * FPS), box: e.box })),
    // Zdania lektora: na planszach po kolei, w scenach w chwilach say() z nagrania.
    voice: voice.map((v, n) => {
      const start = scene.kind === 'title'
        ? NARRATION_DELAY + voice.slice(0, n).reduce((sum, x) => sum + x.duration + GAP, 0)
        : outTime(rec.events.find((e) => e.type === 'say' && e.n === n).t)
      return { file: v.file, text: v.text, frame: Math.round(start * FPS), frames: Math.round(v.duration * FPS) }
    }),
  }
  at += frames / FPS
  return result
})

const props = { fps: FPS, width: timeline.width, height: timeline.height, frames: Math.round(at * FPS), scenes }
writeFileSync('out/props.json', JSON.stringify(props, null, 2))
console.log(`film: ${at.toFixed(1)} s, ${scenes.length} scen`)
