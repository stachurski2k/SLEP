import { useCallback, useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { modelServiceUrl } from '../../api/client'
import type { SignLanguage } from '../../types/learning'
import type { GesturePrediction } from '../../types/lesson'

type StreamStatus = 'idle' | 'connecting' | 'streaming' | 'error'

// Kolejna klatka idzie po odpowiedzi na poprzednią (bez kolejki), ale nie częściej niż co MIN_FRAME_MS.
// model-service przelicza okno przesuwne na sekundy według faktycznego tempa klatek.
const MIN_FRAME_MS = 66
const FRAME_WIDTH = 640

function createFrameStreamUrl(language: SignLanguage) {
  const baseUrl = modelServiceUrl.replace(/\/$/, '')
  const url = new URL(`${baseUrl}/api/v1/frames/stream`, window.location.origin)
  url.protocol = url.protocol === 'https:' || url.protocol === 'wss:' ? 'wss:' : 'ws:'
  // model-service trzyma jeden model na język; bez języka albo bez modelu zamyka połączenie z błędem.
  url.searchParams.set('language', language)
  return url.toString()
}

export function useFrameStream(
  onStatusChange?: (status: StreamStatus, detail?: string) => void,
  onPrediction?: (prediction: GesturePrediction) => void,
  onFrame?: (handDetected: boolean) => void,
) {
  const socketRef = useRef<WebSocket | null>(null)
  const timerRef = useRef<number | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const onStatusChangeRef = useRef(onStatusChange)
  const onPredictionRef = useRef(onPrediction)
  const onFrameRef = useRef(onFrame)
  const [status, setStatus] = useState<StreamStatus>('idle')
  const [framesSent, setFramesSent] = useState(0)
  const [handDetected, setHandDetected] = useState(false)
  const [prediction, setPrediction] = useState<GesturePrediction | null>(null)

  useEffect(() => {
    onStatusChangeRef.current = onStatusChange
    onPredictionRef.current = onPrediction
    onFrameRef.current = onFrame
  }, [onStatusChange, onPrediction, onFrame])

  const stop = useCallback(() => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current)
    timerRef.current = null
    socketRef.current?.close()
    socketRef.current = null
    setStatus('idle')
  }, [])

  const start = useCallback((video: RefObject<HTMLVideoElement | null>, language: SignLanguage) => {
    if (socketRef.current) return
    setFramesSent(0)
    setPrediction(null)
    setStatus('connecting')
    const socket = new WebSocket(createFrameStreamUrl(language))
    socketRef.current = socket
    let active = true
    let errorDetail: string | undefined
    let lastSentAt = 0

    const sendFrame = () => {
      const source = video.current
      if (!active || socket.readyState !== WebSocket.OPEN) return
      if (!source || source.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
        timerRef.current = window.setTimeout(sendFrame, 100)
        return
      }
      const canvas = canvasRef.current ?? document.createElement('canvas')
      canvasRef.current = canvas
      // Proporcje kamery bez zmian: rozciągnięty obraz zmienia położenie punktów względem treningu.
      const width = Math.min(FRAME_WIDTH, source.videoWidth || FRAME_WIDTH)
      canvas.width = width
      canvas.height = Math.round(width * ((source.videoHeight || 360) / (source.videoWidth || FRAME_WIDTH)))
      const context = canvas.getContext('2d')
      if (!context) {
        setStatus('error')
        onStatusChangeRef.current?.('error')
        socket.close()
        return
      }
      context.drawImage(source, 0, 0, canvas.width, canvas.height)
      canvas.toBlob((blob) => {
        if (!blob || socket.readyState !== WebSocket.OPEN) return
        lastSentAt = performance.now()
        socket.send(blob)
      }, 'image/jpeg', 0.7)
    }

    socket.onmessage = (event: MessageEvent<string>) => {
      if (socketRef.current !== socket) return
      const message = JSON.parse(event.data) as {
        type?: string
        detail?: string
        hand_detected?: boolean
        prediction?: GesturePrediction | null
      }
      if (message.type === 'error') {
        errorDetail = message.detail
      } else if (message.type === 'ready') {
        setStatus('streaming')
        onStatusChangeRef.current?.('streaming')
        sendFrame()
      } else if (message.type === 'frame_received') {
        setFramesSent((count) => count + 1)
        setHandDetected(Boolean(message.hand_detected))
        onFrameRef.current?.(Boolean(message.hand_detected))
        if (message.prediction) {
          setPrediction(message.prediction)
          onPredictionRef.current?.(message.prediction)
        }
        timerRef.current = window.setTimeout(sendFrame, Math.max(0, MIN_FRAME_MS - (performance.now() - lastSentAt)))
      }
    }
    socket.onerror = () => setStatus('error')
    socket.onclose = (event) => {
      active = false
      if (socketRef.current !== socket) return
      socketRef.current = null
      if (timerRef.current !== null) window.clearTimeout(timerRef.current)
      timerRef.current = null
      setStatus(event.code === 1000 ? 'idle' : 'error')
      onStatusChangeRef.current?.(event.code === 1000 ? 'idle' : 'error', errorDetail ?? (event.reason || undefined))
    }
  }, [])

  useEffect(() => stop, [stop])
  return { start, stop, status, framesSent, handDetected, prediction }
}
