import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { primaryButtonClass } from '../../components/ui/classes'
import { routes } from '../../router/routes'
import { useFrameStream } from './useFrameStream'

export default function PlaygroundPage() {
  const navigate = useNavigate()
  const videoRef = useRef<HTMLVideoElement>(null)
  const cameraRef = useRef<MediaStream | null>(null)
  const { testConnection, status } = useFrameStream()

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
      }
    }).catch((error: unknown) => {
      if (active) toast.error(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'Camera access is required for Playground.'
        : 'Could not start camera.')
    })
    return () => {
      active = false
      cameraRef.current?.getTracks().forEach((track) => track.stop())
      cameraRef.current = null
    }
  }, [])

  return (
    <section className="mx-auto w-full max-w-4xl py-2">
      <div className="mb-6 flex items-center gap-4">
        <button type="button" className="grid size-10 place-items-center rounded-xl border border-slate-400/15 bg-slate-400/5 text-xl text-muted" onClick={() => navigate(routes.lessons)} aria-label="Back to lessons">×</button>
        <div>
          <h1 className="m-0 text-3xl font-bold text-foreground">Playground</h1>
          <p className="m-0 mt-1 text-sm text-muted">Test sending live camera frames to the model service.</p>
        </div>
      </div>
      <div className="mb-3 flex flex-wrap justify-center gap-2">
        <button type="button" className={primaryButtonClass} disabled={status === 'connecting'} onClick={testConnection}>
          {status === 'connecting' ? 'Testing connection…' : 'Send test packet'}
        </button>
      </div>
      <div className="relative aspect-video overflow-hidden rounded-[28px] border border-slate-400/30 bg-[#0a1018] shadow-2xl">
        <video ref={videoRef} className="absolute inset-0 size-full object-cover [-webkit-transform:scaleX(-1)]" aria-label="Camera preview" autoPlay muted playsInline />
        <div className="absolute top-4 right-4 rounded-full bg-black/60 px-4 py-2 text-sm font-medium text-foreground" role="status" aria-live="polite">
          {status === 'streaming' ? 'Backend connection confirmed' : status === 'connecting' ? 'Waiting for backend…' : status === 'error' ? 'Backend connection failed' : 'Camera active'}
        </div>
      </div>
    </section>
  )
}
