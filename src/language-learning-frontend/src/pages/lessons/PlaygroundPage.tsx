import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { useFrameStream } from './useFrameStream'
import { inputClass } from '../../components/ui/classes'
import { signLanguages, staticLessonLanguage } from '../../data/languages'
import type { SignLanguage } from '../../types/learning'
import type { GesturePrediction } from '../../types/lesson'

const languageStorageKey = 'slep:playground-language'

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
  const [gestureHistory, setGestureHistory] = useState<Array<GesturePrediction & { id: number }>>([])
  const { start, stop, status, framesSent, handDetected, prediction } = useFrameStream(
    (streamStatus, detail) => setStreamError(streamStatus === 'error' ? detail ?? null : null),
    (next) => setGestureHistory((history) => [...history, { ...next, id: Date.now() + Math.random() }]),
  )

  useEffect(() => {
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
      if (active) toast.error(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'Camera access is required for Playground.'
        : 'Could not start camera.')
    })
    return () => {
      active = false
      stop()
      cameraRef.current?.getTracks().forEach((track) => track.stop())
      cameraRef.current = null
    }
  }, [start, stop, language])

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
      <div className="relative aspect-video overflow-hidden rounded-[28px] border border-slate-400/30 bg-[#0a1018] shadow-2xl">
        <video ref={videoRef} className="absolute inset-0 size-full object-cover" aria-label="Camera preview" autoPlay muted playsInline />
        <div className="absolute top-4 right-4 rounded-full bg-black/60 px-4 py-2 text-sm font-medium text-foreground" role="status" aria-live="polite">
          {status === 'streaming' ? 'Live analysis active' : status === 'connecting' ? 'Connecting to model…' : status === 'error' ? streamError ?? 'Backend connection failed' : 'Starting camera…'}
        </div>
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
