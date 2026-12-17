// Film: plansze tytułowe, nagrania scen z przybliżeniami i przyspieszeniami, napisy, lektor i muzyka.
// Dane: out/props.json (build-props.mjs); pliki z out/ (--public-dir).
import {
  AbsoluteFill, Audio, Easing, OffthreadVideo, Sequence, interpolate, staticFile, useCurrentFrame,
} from 'remotion'

const W = 1920
const H = 1080
const FONT = 'Inter, "DejaVu Sans", sans-serif'
// Kolory aplikacji (ciemne tło, akcenty zielony i niebieski) i znaczników z pracy.
const BG = '#0c121c'
const ACCENT = '#3dd9b3'
const BLUE = '#4b7bff'
const MARK = '#F59E0B'
const ZOOM_FRAMES = 36
// Przenikanie przy planszach tytułowych; między scenami ekranu jest zwykłe cięcie.
const FADE_FRAMES = 24
const MAX_ZOOM = 1.8
const MUSIC = 0.22
const MUSIC_UNDER_VOICE = 0.07

const ease = Easing.bezier(0.45, 0, 0.25, 1)

// Przekształcenie ekranu dla prostokąta (px CSS): skala i przesunięcie, bez wychodzenia poza kadr.
function cameraFor(box) {
  if (!box) return { s: 1, x: 0, y: 0 }
  const s = Math.max(1, Math.min(MAX_ZOOM, W / box.w, H / box.h))
  const cx = box.x + box.w / 2
  const cy = box.y + box.h / 2
  const clamp = (v, min) => Math.min(0, Math.max(min, v))
  return { s, x: clamp(W / 2 - cx * s, W - W * s), y: clamp(H / 2 - cy * s, H - H * s) }
}

function cameraAt(frame, zooms) {
  let from = { s: 1, x: 0, y: 0 }
  let current = from
  for (const z of zooms) {
    if (frame < z.frame) break
    const target = cameraFor(z.box)
    const p = ease(Math.min(1, (frame - z.frame) / ZOOM_FRAMES))
    from = current
    current = {
      s: from.s + (target.s - from.s) * p,
      x: from.x + (target.x - from.x) * p,
      y: from.y + (target.y - from.y) * p,
    }
  }
  return current
}

const Background = () => (
  <AbsoluteFill
    style={{
      background: `radial-gradient(circle at 15% 10%, rgba(52,211,153,0.16), transparent 35%),
        radial-gradient(circle at 85% 15%, rgba(59,130,246,0.18), transparent 38%),
        linear-gradient(180deg, #111a28, ${BG})`,
    }}
  />
)

const TitleCard = ({ scene }) => {
  const f = useCurrentFrame()
  const inP = interpolate(f, [0, 20], [0, 1], { extrapolateRight: 'clamp', easing: ease })
  const opacity = interpolate(f, [0, FADE_FRAMES, scene.frames - FADE_FRAMES, scene.frames], [0, 1, 1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  return (
    <AbsoluteFill style={{ opacity }}>
      <Background />
      <AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center', fontFamily: FONT, color: '#f5f7fb' }}>
        <div style={{ opacity: inP, transform: `translateY(${(1 - inP) * 30}px)`, textAlign: 'center' }}>
          <div style={{ fontSize: 30, letterSpacing: 8, color: ACCENT, fontWeight: 600, marginBottom: 28 }}>SLEP</div>
          <div style={{ fontSize: 84, fontWeight: 700, lineHeight: 1.1 }}>{scene.title}</div>
          {scene.subtitle ? (
            <div style={{ fontSize: 36, marginTop: 28, color: '#aeb9cc', maxWidth: 1300 }}>{scene.subtitle}</div>
          ) : null}
          <div style={{ height: 6, width: 160 * inP, margin: '44px auto 0', borderRadius: 3,
            background: `linear-gradient(90deg, ${ACCENT}, ${BLUE})` }} />
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  )
}

const StepChip = ({ scene }) => {
  const f = useCurrentFrame()
  // Wjeżdża z góry i zostaje do końca sceny.
  const p = interpolate(f, [8, 26], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: ease })
  return (
    <div style={{
      position: 'absolute', left: 24, top: 20, opacity: p,
      transform: `translateY(${(1 - p) * -30}px)`,
      display: 'flex', alignItems: 'center', gap: 14, padding: '10px 22px 10px 12px',
      background: BG, border: '1px solid rgba(255,255,255,0.12)', borderRadius: 14,
      boxShadow: '0 10px 30px rgba(0,0,0,0.45)', fontFamily: FONT, color: '#f5f7fb',
    }}>
      <div style={{ width: 40, height: 40, borderRadius: 11, display: 'grid', placeItems: 'center',
        background: `linear-gradient(135deg, ${ACCENT}, ${BLUE})`, color: BG, fontSize: 22, fontWeight: 800 }}>
        {scene.step}
      </div>
      <div>
        <div style={{ fontSize: 14, color: '#8fa0b8', letterSpacing: 2 }}>KROK {scene.step} / {scene.steps}</div>
        <div style={{ fontSize: 24, fontWeight: 700 }}>{scene.title}</div>
      </div>
    </div>
  )
}

const FastBadge = ({ rate }) => (
  <div style={{
    position: 'absolute', right: 48, top: 40, padding: '10px 20px', borderRadius: 14, fontFamily: FONT,
    fontSize: 28, fontWeight: 700, color: BG, background: MARK, boxShadow: '0 8px 30px rgba(0,0,0,0.4)',
  }}>
    ⏩ przyspieszone ×{rate}
  </div>
)

const Subtitles = ({ voice }) => {
  const f = useCurrentFrame()
  const cue = voice.find((v) => f >= v.frame && f < v.frame + v.frames + 6)
  if (!cue) return null
  const p = interpolate(f, [cue.frame, cue.frame + 6], [0, 1], { extrapolateRight: 'clamp' })
  return (
    <div style={{ position: 'absolute', left: 0, right: 0, bottom: 48, display: 'flex', justifyContent: 'center', opacity: p }}>
      <div style={{
        maxWidth: 1500, padding: '14px 28px', borderRadius: 14, background: 'rgba(8,12,18,0.82)',
        color: '#f5f7fb', fontFamily: FONT, fontSize: 36, lineHeight: 1.3, textAlign: 'center',
      }}>
        {cue.text}
      </div>
    </div>
  )
}

const ScreenScene = ({ scene, fadeIn, fadeOut }) => {
  const f = useCurrentFrame()
  const cam = cameraAt(f, scene.zooms)
  const a = fadeIn ? FADE_FRAMES : 0
  const b = fadeOut ? FADE_FRAMES : 0
  const fade = interpolate(f, [0, a + 0.001, scene.frames - b - 0.001, scene.frames], [fadeIn ? 0 : 1, 1, 1, fadeOut ? 0 : 1],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  const fast = scene.segments.find((s) => s.rate > 1 && f >= s.start && f < s.start + s.frames)
  return (
    <AbsoluteFill style={{ backgroundColor: BG, opacity: fade }}>
      <AbsoluteFill style={{ transformOrigin: '0 0', transform: `translate(${cam.x}px, ${cam.y}px) scale(${cam.s})` }}>
        {scene.segments.map((s) => (
          <Sequence key={s.start} from={s.start} durationInFrames={s.frames}>
            <OffthreadVideo src={staticFile(scene.video)} startFrom={s.srcFrom} playbackRate={s.rate} muted
              style={{ width: W, height: H }} />
          </Sequence>
        ))}
      </AbsoluteFill>
      {fast ? <FastBadge rate={fast.rate} /> : null}
      <StepChip scene={scene} />
    </AbsoluteFill>
  )
}

export const Demo = ({ scenes, frames }) => {
  // Muzyka ściszana pod lektorem, z wejściem i wyciszeniem na końcu.
  const voiced = scenes.flatMap((s) => s.voice.map((v) => [s.from + v.frame, s.from + v.frame + v.frames]))
  const musicVolume = (f) => {
    const duck = Math.max(0, ...voiced.map(([a, b]) =>
      interpolate(f, [a - 15, a, b, b + 20], [0, 1, 1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })))
    const base = MUSIC - (MUSIC - MUSIC_UNDER_VOICE) * duck
    const edge = interpolate(f, [0, 30, frames - 60, frames], [0, 1, 1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
    return base * edge
  }
  return (
    <AbsoluteFill style={{ backgroundColor: BG }}>
      <Audio src={staticFile('music.mp3')} loop volume={musicVolume} />
      {scenes.map((scene, i) => (
        <Sequence key={scene.id} from={scene.from} durationInFrames={scene.frames}>
          {scene.kind === 'title' ? <TitleCard scene={scene} /> : (
            <ScreenScene scene={scene} fadeIn={scenes[i - 1]?.kind === 'title'} fadeOut={scenes[i + 1]?.kind === 'title'} />
          )}
          {scene.voice.map((v) => (
            <Sequence key={v.file} from={v.frame} durationInFrames={v.frames + 5}>
              <Audio src={staticFile(v.file)} />
            </Sequence>
          ))}
          <Subtitles voice={scene.voice} />
        </Sequence>
      ))}
    </AbsoluteFill>
  )
}
