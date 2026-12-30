import { useEffect, useRef, useState } from 'react'
import { cameraProblem, cameraProblemMessage, cameraSupported, watchCameraPermission } from './camera'
import type { CameraProblem } from './camera'
import { useFrameStream } from './useFrameStream'
import { useSpeech } from './useSpeech'
import { inputClass, primaryButtonClass } from '../../components/ui/classes'
import { signLanguages, staticLessonLanguage } from '../../data/languages'
import type { SignLanguage } from '../../types/learning'
import type { GesturePrediction } from '../../types/lesson'

const languageStorageKey = 'slep:playground-language'
const readAloudStorageKey = 'slep:playground-read-aloud'

function readStoredReadAloud(): boolean {
  try {
    return localStorage.getItem(readAloudStorageKey) === 'true'
  } catch {
    return false
  }
}

// Etykiety ASL są wielkimi literami; małe litery syntezator czyta jako słowo, a nie jako litery.
const spokenLabel = (label: string) => label.toLowerCase()

function readStoredLanguage(): SignLanguage {
  try {
    const stored = localStorage.getItem(languageStorageKey)
    if (signLanguages.some((item) => item.value === stored)) return stored as SignLanguage
  } catch {
    // Przeglądarka bez dostępu do localStorage
  }
  return staticLessonLanguage
}

const formatMargin = (margin: number | null) => (margin === null ? '—' : margin.toFixed(2))

export default function PlaygroundPage() {
  const videoRef = useRef<HTMLVideoElement>(null)
  const cameraRef = useRef<MediaStream | null>(null)
  // Język wybiera model w model-service; zmiana otwiera strumień na nowo.
  const [language, setLanguage] = useState<SignLanguage>(readStoredLanguage)
  const [streamError, setStreamError] = useState<string | null>(null)
  const [cameraIssue, setCameraIssue] = useState<CameraProblem | null>(() => (cameraSupported() ? null : 'unsupported'))
  // Zwiększany przez Try again i po nadaniu zgody na kamerę; ponownie uruchamia kamerę i strumień.
  const [cameraAttempt, setCameraAttempt] = useState(0)
  const [gestureHistory, setGestureHistory] = useState<Array<GesturePrediction & { id: number }>>([])
  // Czytanie na głos każdej nowej glosy; ref, bo wywołanie zwrotne strumienia nie widzi nowego stanu.
  const [readAloud, setReadAloud] = useState(readStoredReadAloud)
  const readAloudRef = useRef(readAloud)
  const { speak, cancel, supported: speechSupported } = useSpeech(language)
  const { start, stop, status, framesSent, handDetected, prediction } = useFrameStream(
    (streamStatus, detail) => setStreamError(streamStatus === 'error' ? detail ?? null : null),
    (next) => {
      setGestureHistory((history) => [...history, { ...next, id: Date.now() + Math.random() }])
      if (readAloudRef.current) speak(spokenLabel(next.label))
    },
  )

  useEffect(() => watchCameraPermission(() => {
    setCameraIssue(null)
    setCameraAttempt((attempt) => attempt + 1)
  }), [])

  useEffect(() => {
    if (!cameraSupported()) return
    let active = true
    void navigator.mediaDevices.getUserMedia({ video: true, audio: false }).then(async (camera) => {
      if (!active) {
        camera.getTracks().forEach((track) => track.stop())
        return
      }
      cameraRef.current = camera
      if (videoRef.current) {
        videoRef.current.srcObject = camera
        await videoRef.current.play().catch(() => undefined)
        start(videoRef, language)
      }
    }).catch((error: unknown) => {
      if (active) setCameraIssue(cameraProblem(error))
    })
    return () => {
      active = false
      stop()
      cameraRef.current?.getTracks().forEach((track) => track.stop())
      cameraRef.current = null
    }
  }, [start, stop, language, cameraAttempt])

  const toggleReadAloud = (next: boolean) => {
    setReadAloud(next)
    readAloudRef.current = next
    if (!next) cancel()
    try {
      localStorage.setItem(readAloudStorageKey, String(next))
    } catch {
      // Bez zapamiętania wyboru
    }
  }

  const speakAll = () => speak(gestureHistory.map((gesture) => spokenLabel(gesture.label)).join(' '), true)

  const changeLanguage = (next: SignLanguage) => {
    setLanguage(next)
    try {
      localStorage.setItem(languageStorageKey, next)
    } catch {
      // Bez zapamiętania wyboru
    }
  }

  return (
    <section className="mx-auto w-full max-w-4xl py-2">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="m-0 text-3xl font-bold text-foreground">Playground</h1>
          <p className="m-0 mt-1 text-sm text-muted">Live camera analysis. Keep showing gestures to see recognized results.</p>
        </div>
        <div className="flex flex-wrap items-end gap-4">
        <label className="flex items-center gap-2 pb-2 text-sm font-medium text-muted" title={speechSupported ? 'Speak each recognized sign' : 'Speech synthesis is not supported in this browser'}>
          <input
            type="checkbox"
            checked={readAloud}
            disabled={!speechSupported}
            onChange={(e) => toggleReadAloud(e.target.checked)}
            className="size-4 accent-emerald-400"
          />
          Read aloud
        </label>
        <label className="flex flex-col gap-1 text-xs font-semibold text-muted">
          Sign language
          <select
            value={language}
            onChange={(e) => changeLanguage(e.target.value as SignLanguage)}
            className={`${inputClass} !py-2 text-sm`}
          >
            {signLanguages.map((item) => (
              <option key={item.value} value={item.value}>{item.label}</option>
            ))}
          </select>
        </label>
        </div>
      </div>
      <div className="relative aspect-video overflow-hidden rounded-[28px] border border-slate-400/30 bg-[#0a1018] shadow-2xl">
        <video ref={videoRef} className="absolute inset-0 size-full object-cover" aria-label="Camera preview" autoPlay muted playsInline />
        {cameraIssue ? (
          <div className="absolute inset-0 grid place-items-center bg-black/70 p-4" role="status" aria-live="polite">
            <div className="flex max-w-sm flex-col items-center gap-3 text-center">
              <h2 className="m-0 text-xl font-bold text-foreground">Camera not available</h2>
              <p className="m-0 text-sm text-soft">{cameraProblemMessage[cameraIssue]}</p>
              {cameraIssue !== 'unsupported' && (
                <button
                  type="button"
                  className={primaryButtonClass}
                  onClick={() => {
                    setCameraIssue(null)
                    setCameraAttempt((attempt) => attempt + 1)
                  }}
                >
                  Try again
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="absolute top-4 right-4 rounded-full bg-black/60 px-4 py-2 text-sm font-medium text-foreground" role="status" aria-live="polite">
            {status === 'streaming' ? 'Live analysis active' : status === 'connecting' ? 'Connecting to model…' : status === 'error' ? streamError ?? 'Backend connection failed' : 'Starting camera…'}
          </div>
        )}
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-slate-400/15 bg-surface/80 p-4 text-sm text-foreground" aria-live="polite">
          <h2 className="m-0 mb-3 text-base font-semibold">Current analysis</h2>
          <p className="m-0">Frames analyzed: {framesSent}</p>
          <p className="m-0 mt-1">Hand detected: {handDetected ? 'Yes' : 'No'}</p>
          <p className="m-0 mt-3 font-semibold">
            {prediction
              ? `Gesture: ${prediction.label} · score ${prediction.score.toFixed(2)} · margin ${formatMargin(prediction.margin)}`
              : 'Gesture: waiting for a stable prediction…'}
          </p>
        </div>

        <div className="rounded-xl border border-slate-400/15 bg-surface/80 p-4 text-sm text-foreground" aria-live="polite">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="m-0 text-base font-semibold">Recognized gestures ({gestureHistory.length})</h2>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={gestureHistory.length === 0 || !speechSupported}
                className="rounded-lg border border-emerald-400/25 px-3 py-1.5 text-xs font-medium text-positive enabled:hover:bg-emerald-400/10 disabled:opacity-40"
                onClick={speakAll}
              >
                Speak all
              </button>
              <button
                type="button"
                disabled={gestureHistory.length === 0}
                className="rounded-lg border border-slate-400/20 px-3 py-1.5 text-xs font-medium text-muted enabled:hover:text-foreground disabled:opacity-40"
                onClick={() => setGestureHistory((history) => history.slice(0, -1))}
              >
                Remove last
              </button>
              <button
                type="button"
                disabled={gestureHistory.length === 0}
                className="rounded-lg border border-red-400/25 px-3 py-1.5 text-xs font-medium text-red-300 enabled:hover:bg-red-400/10 disabled:opacity-40"
                onClick={() => setGestureHistory([])}
              >
                Clear all
              </button>
            </div>
          </div>
          {gestureHistory.length === 0 ? (
            <p className="m-0 text-muted">No gestures recognized yet.</p>
          ) : (
            <ol className="m-0 max-h-56 list-decimal space-y-1 overflow-y-auto pl-5">
              {gestureHistory.map((gesture) => (
                <li key={gesture.id} className="py-0.5">
                  <span className="font-semibold">{gesture.label}</span>
                  <span className="text-muted"> · score {gesture.score.toFixed(2)} · margin {formatMargin(gesture.margin)}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </section>
  )
}
