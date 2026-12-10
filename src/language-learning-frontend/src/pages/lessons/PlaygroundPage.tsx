import { useEffect, useRef } from 'react'
import { toast } from 'sonner'
import { useFrameStream } from './useFrameStream'

export default function PlaygroundPage() {
  const videoRef = useRef<HTMLVideoElement>(null)
  const cameraRef = useRef<MediaStream | null>(null)
  const { start, stop, status, framesSent, handDetected, prediction } = useFrameStream()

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
        start(videoRef)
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
  }, [start, stop])

  return (
    <section className="mx-auto w-full max-w-4xl py-2">
      <div className="mb-6 flex items-center gap-4">
        <div>
          <h1 className="m-0 text-3xl font-bold text-foreground">Playground</h1>
          <p className="m-0 mt-1 text-sm text-muted">Live camera analysis. Keep showing gestures to see recognized results.</p>
        </div>
      </div>
      <div className="relative aspect-video overflow-hidden rounded-[28px] border border-slate-400/30 bg-[#0a1018] shadow-2xl">
        <video ref={videoRef} className="absolute inset-0 size-full object-cover [-webkit-transform:scaleX(-1)]" aria-label="Camera preview" autoPlay muted playsInline />
        <div className="absolute top-4 right-4 rounded-full bg-black/60 px-4 py-2 text-sm font-medium text-foreground" role="status" aria-live="polite">
          {status === 'streaming' ? 'Live analysis active' : status === 'connecting' ? 'Connecting to model…' : status === 'error' ? 'Backend connection failed' : 'Starting camera…'}
        </div>
      </div>
      <div className="mt-3 rounded-xl border border-slate-400/15 bg-surface/80 p-4 text-sm text-foreground" aria-live="polite">
        <p className="m-0">Frames analyzed: {framesSent}</p>
        <p className="m-0 mt-1">Hand detected: {handDetected ? 'Yes' : 'No'}</p>
        <p className="m-0 mt-2 font-semibold">
          {prediction
            ? `Gesture: ${prediction.label} · score ${prediction.score.toFixed(2)} · margin ${prediction.margin.toFixed(2)}`
            : 'Gesture: waiting for a stable prediction…'}
        </p>
      </div>
    </section>
  )
}
