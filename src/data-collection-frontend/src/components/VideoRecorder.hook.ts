import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

export type CameraStatus = 'starting' | 'ready' | 'error'
export type RecorderPhase = 'ready' | 'countdown' | 'recording' | 'review'

export type Recording = {
  blob: Blob
  url: string
  mimeType: string
  // Measured here: browser recordings (webm) usually carry no duration metadata.
  durationSeconds: number
}

// Safari has no webm recording, so fall back to mp4.
const MIME_TYPE_CANDIDATES = [
  'video/webm;codecs=vp9',
  'video/webm;codecs=vp8',
  'video/webm',
  'video/mp4',
]

export function isRecordingSupported() {
  return (
    window.isSecureContext &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof MediaRecorder !== 'undefined'
  )
}

function pickMimeType() {
  return MIME_TYPE_CANDIDATES.find((type) => MediaRecorder.isTypeSupported(type)) ?? ''
}

function stopStream(stream: MediaStream | null) {
  stream?.getTracks().forEach((track) => track.stop())
}

function describeCameraError(error: unknown) {
  if (error instanceof DOMException) {
    if (error.name === 'NotAllowedError') return 'Camera access was denied. Allow it in the browser and retry.'
    if (error.name === 'NotFoundError') return 'No camera was found on this device.'
    if (error.name === 'NotReadableError') return 'The camera is used by another application.'
  }
  return 'Could not start the camera.'
}

export function useVideoRecorder() {
  const previewRef = useRef<HTMLVideoElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const timersRef = useRef<number[]>([])
  const recordingUrlRef = useRef<string | null>(null)

  const [cameraStatus, setCameraStatus] = useState<CameraStatus>('starting')
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [cameraAttempt, setCameraAttempt] = useState(0)
  const [phase, setPhase] = useState<RecorderPhase>('ready')
  const [countdown, setCountdown] = useState(0)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [recording, setRecording] = useState<Recording | null>(null)

  const clearTimers = () => {
    timersRef.current.forEach((id) => window.clearTimeout(id))
    timersRef.current = []
  }

  const replaceRecording = (next: Recording | null) => {
    if (recordingUrlRef.current) URL.revokeObjectURL(recordingUrlRef.current)
    recordingUrlRef.current = next?.url ?? null
    setRecording(next)
  }

  useEffect(() => {
    if (!isRecordingSupported()) return

    let isCancelled = false
    navigator.mediaDevices
      // Without a frame rate many webcams drop to 7.5 or 15 fps in dim light.
      .getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } },
        audio: false,
      })
      .then((stream) => {
        if (isCancelled) {
          stopStream(stream)
          return
        }
        streamRef.current = stream
        if (previewRef.current) {
          previewRef.current.srcObject = stream
          void previewRef.current.play().catch(() => undefined)
        }
        setCameraError(null)
        setCameraStatus('ready')
      })
      .catch((error: unknown) => {
        if (isCancelled) return
        setCameraError(describeCameraError(error))
        setCameraStatus('error')
      })

    return () => {
      isCancelled = true
      stopStream(streamRef.current)
      streamRef.current = null
    }
  }, [cameraAttempt])

  useEffect(() => {
    const timers = timersRef
    const recorderHolder = recorderRef
    const urlHolder = recordingUrlRef
    return () => {
      timers.current.forEach((id) => window.clearTimeout(id))
      const recorder = recorderHolder.current
      if (recorder && recorder.state !== 'inactive') {
        recorder.onstop = null
        recorder.stop()
      }
      if (urlHolder.current) URL.revokeObjectURL(urlHolder.current)
    }
  }, [])

  const retryCamera = () => {
    setCameraStatus('starting')
    setCameraAttempt((attempt) => attempt + 1)
  }

  const startRecording = (stream: MediaStream, durationSeconds: number) => {
    const mimeType = pickMimeType()
    let recorder: MediaRecorder
    try {
      recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
    } catch {
      toast.error('This browser cannot record video.')
      setPhase('ready')
      return
    }

    const chunks: BlobPart[] = []
    let startedAt = 0

    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunks.push(event.data)
    }

    recorder.onstart = () => {
      startedAt = performance.now()
      setElapsedSeconds(0)
      setPhase('recording')
      timersRef.current.push(
        window.setInterval(() => setElapsedSeconds((performance.now() - startedAt) / 1000), 100),
        window.setTimeout(() => {
          if (recorder.state !== 'inactive') recorder.stop()
        }, durationSeconds * 1000),
      )
    }

    recorder.onstop = () => {
      clearTimers()
      recorderRef.current = null
      const type = recorder.mimeType || mimeType || 'video/webm'
      const blob = new Blob(chunks, { type })
      if (blob.size === 0) {
        toast.error('The recording is empty. Please try again.')
        setPhase('ready')
        return
      }
      replaceRecording({
        blob,
        url: URL.createObjectURL(blob),
        mimeType: type,
        durationSeconds: (performance.now() - startedAt) / 1000,
      })
      setPhase('review')
    }

    recorder.onerror = () => {
      recorder.onstop = null
      clearTimers()
      recorderRef.current = null
      toast.error('Recording failed. Please try again.')
      setPhase('ready')
    }

    recorderRef.current = recorder
    recorder.start()
  }

  const start = (countdownSeconds: number, durationSeconds: number) => {
    const stream = streamRef.current
    if (!stream || phase !== 'ready') return

    if (countdownSeconds <= 0) {
      setPhase('countdown')
      startRecording(stream, durationSeconds)
      return
    }

    let remaining = countdownSeconds
    setCountdown(remaining)
    setPhase('countdown')
    const intervalId = window.setInterval(() => {
      remaining -= 1
      if (remaining > 0) {
        setCountdown(remaining)
        return
      }
      window.clearInterval(intervalId)
      startRecording(stream, durationSeconds)
    }, 1000)
    timersRef.current.push(intervalId)
  }

  // Drops the current recording and goes back to the live preview.
  const discard = () => {
    replaceRecording(null)
    setPhase('ready')
  }

  return {
    previewRef,
    cameraStatus,
    cameraError,
    retryCamera,
    phase,
    countdown,
    elapsedSeconds,
    recording,
    start,
    discard,
  }
}
