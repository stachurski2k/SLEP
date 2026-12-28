import { useCallback, useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { DEFAULT_MODEL_LANGUAGE, modelServiceUrl } from '../../api/client'
import type { GesturePrediction } from '../../types/lesson'

type StreamStatus = 'idle' | 'connecting' | 'streaming' | 'error'

function createFrameStreamUrl() {
  const baseUrl = modelServiceUrl.replace(/\/$/, '')
  const url = new URL(`${baseUrl}/api/v1/frames/stream`, window.location.origin)
  url.protocol = url.protocol === 'https:' || url.protocol === 'wss:' ? 'wss:' : 'ws:'
  url.searchParams.set('language', DEFAULT_MODEL_LANGUAGE)
  return url.toString()
}

export function useFrameStream(onStatusChange?: (status: StreamStatus) => void) {
  const socketRef = useRef<WebSocket | null>(null)
  const timerRef = useRef<number | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const onStatusChangeRef = useRef(onStatusChange)
  const [status, setStatus] = useState<StreamStatus>('idle')
  const [framesSent, setFramesSent] = useState(0)
  const [handDetected, setHandDetected] = useState(false)
  const [prediction, setPrediction] = useState<GesturePrediction | null>(null)

  useEffect(() => {
    onStatusChangeRef.current = onStatusChange
  }, [onStatusChange])

  const stop = useCallback(() => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current)
    timerRef.current = null
    socketRef.current?.close()
    socketRef.current = null
    setStatus('idle')
  }, [])

  const start = useCallback((video: RefObject<HTMLVideoElement | null>) => {
    if (socketRef.current) return
    setFramesSent(0)
    setPrediction(null)
    setStatus('connecting')
    const socket = new WebSocket(createFrameStreamUrl())
    socketRef.current = socket
    let active = true

    const sendFrame = () => {
      const source = video.current
      if (!active || socket.readyState !== WebSocket.OPEN) return
      if (!source || source.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
        timerRef.current = window.setTimeout(sendFrame, 100)
        return
      }
      const canvas = canvasRef.current ?? document.createElement('canvas')
      canvasRef.current = canvas
      canvas.width = 640
      canvas.height = 360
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
        socket.send(blob)
      }, 'image/jpeg', 0.7)
    }

    socket.onmessage = (event: MessageEvent<string>) => {
      if (socketRef.current !== socket) return
      const message = JSON.parse(event.data) as {
        type?: string
        hand_detected?: boolean
        prediction?: GesturePrediction | null
      }
      if (message.type === 'ready') {
        setStatus('streaming')
        onStatusChangeRef.current?.('streaming')
        sendFrame()
      } else if (message.type === 'frame_received') {
        setFramesSent((count) => count + 1)
        setHandDetected(Boolean(message.hand_detected))
        if (message.prediction) setPrediction(message.prediction)
        timerRef.current = window.setTimeout(sendFrame, 100)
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
      onStatusChangeRef.current?.(event.code === 1000 ? 'idle' : 'error')
    }
  }, [])

  useEffect(() => stop, [stop])
  return { start, stop, status, framesSent, handDetected, prediction }
}
