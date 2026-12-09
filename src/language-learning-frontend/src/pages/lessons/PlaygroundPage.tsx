import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { primaryButtonClass } from '../../components/ui/classes'
import { routes } from '../../router/routes'
import { useFrameStream } from './useFrameStream'

export default function PlaygroundPage() {
  const navigate = useNavigate()
  const videoRef = useRef<HTMLVideoElement>(null)
  const cameraRef = useRef<MediaStream | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const recordingChunksRef = useRef<Blob[]>([])
  const [isRecording, setIsRecording] = useState(false)
  const [recordingUrl, setRecordingUrl] = useState<string | null>(null)
  const { start, stop, status, framesSent } = useFrameStream(videoRef)

  useEffect(() => () => {
    stop()
    recorderRef.current?.stop()
    cameraRef.current?.getTracks().forEach((track) => track.stop())
    if (recordingUrl) URL.revokeObjectURL(recordingUrl)
  }, [stop, recordingUrl])

  const ensureCamera = async () => {
    if (cameraRef.current) return cameraRef.current
    const camera = await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
    cameraRef.current = camera
    if (videoRef.current) {
      videoRef.current.srcObject = camera
      await videoRef.current.play()
    }
    return camera
  }

  const startRecording = async () => {
    if (!window.MediaRecorder) {
      toast.error('This browser does not support video recording.')
      return
    }
    try {
      const camera = await ensureCamera()
      if (recordingUrl) URL.revokeObjectURL(recordingUrl)
      setRecordingUrl(null)
      recordingChunksRef.current = []
      const recorder = new MediaRecorder(camera, { mimeType: 'video/webm' })
      recorderRef.current = recorder
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) recordingChunksRef.current.push(event.data)
      }
      recorder.onstop = () => {
        const recording = new Blob(recordingChunksRef.current, { type: 'video/webm' })
        setRecordingUrl(URL.createObjectURL(recording))
        setIsRecording(false)
      }
      recorder.onerror = () => {
        setIsRecording(false)
        toast.error('Video recording failed.')
      }
      recorder.start()
      setIsRecording(true)
    } catch (error) {
      toast.error(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'Camera access is required to record.'
        : 'Could not start camera recording.')
    }
  }

  const stopRecording = () => {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
  }

  const toggleStream = async () => {
    if (status === 'streaming' || status === 'connecting') {
      stop()
      cameraRef.current?.getTracks().forEach((track) => track.stop())
      cameraRef.current = null
      return
    }

    try {
      await ensureCamera()
      start()
    } catch (error) {
      cameraRef.current?.getTracks().forEach((track) => track.stop())
      cameraRef.current = null
      toast.error(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'Camera access is required to send frames.'
        : 'Could not start camera frame streaming.')
    }
  }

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
        <button type="button" className={primaryButtonClass} onClick={() => void toggleStream()}>
          {status === 'streaming' || status === 'connecting' ? 'Stop frame stream' : 'Send camera frames to backend'}
        </button>
        {!isRecording ? (
          <button type="button" className="rounded-xl border border-red-300/40 bg-red-500/15 px-5 py-3 text-sm font-semibold text-foreground hover:bg-red-500/25" onClick={() => void startRecording()}>
            Start recording
          </button>
        ) : (
          <button type="button" className="rounded-xl border border-red-300/50 bg-red-600 px-5 py-3 text-sm font-semibold text-white hover:bg-red-500" onClick={stopRecording}>
            Stop recording
          </button>
        )}
      </div>
      {recordingUrl && (
        <div className="mt-3 text-center">
          <a className="text-sm font-semibold text-positive underline" href={recordingUrl} download="playground-recording.webm">Download recording</a>
        </div>
      )}
      <div className="relative aspect-video overflow-hidden rounded-[28px] border border-slate-400/30 bg-[#0a1018] shadow-2xl">
        <video ref={videoRef} className="absolute inset-0 size-full object-cover [-webkit-transform:scaleX(-1)]" aria-label="Camera preview" autoPlay muted playsInline />
        <div className="absolute top-4 right-4 rounded-full bg-black/60 px-4 py-2 text-sm font-medium text-foreground" role="status" aria-live="polite">
          {status === 'streaming' ? `Sending frames · ${framesSent} received` : status === 'connecting' ? 'Connecting…' : status === 'error' ? 'Frame stream connection failed' : 'Frame stream stopped'}
        </div>
      </div>
    </section>
  )
}
