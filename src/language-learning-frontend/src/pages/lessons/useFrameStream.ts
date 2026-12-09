import { useCallback, useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { modelServiceUrl } from '../../api/client'

type StreamStatus = 'idle' | 'connecting' | 'streaming' | 'error'

function createFrameStreamUrl() {
  const baseUrl = modelServiceUrl.replace(/\/$/, '')
  const url = new URL(`${baseUrl}/api/v1/frames/stream`, window.location.origin)
  url.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return url.toString()
}

export function useFrameStream(videoRef: RefObject<HTMLVideoElement | null>) {
  const socketRef = useRef<WebSocket | null>(null)
  const timerRef = useRef<number | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [status, setStatus] = useState<StreamStatus>('idle')
  const [framesSent, setFramesSent] = useState(0)

  const stop = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current)
      timerRef.current = null
    }
    socketRef.current?.close()
    socketRef.current = null
    setStatus('idle')
  }, [])

  const start = useCallback(() => {
    if (socketRef.current) return

    setFramesSent(0)
    setStatus('connecting')

    const socket = new WebSocket(createFrameStreamUrl())
    socketRef.current = socket

    const sendFrame = () => {
      const video = videoRef.current
      if (!video || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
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
        socket.close()
        return
      }

      context.drawImage(video, 0, 0, canvas.width, canvas.height)
      canvas.toBlob(
        (frame) => {
          if (!frame) {
            setStatus('error')
            socket.close()
            return
          }
          if (socket.readyState !== WebSocket.OPEN) return
          socket.send(frame)
        },
        'image/jpeg',
        0.7,
      )
    }

    socket.onmessage = (event: MessageEvent<string>) => {
      const message = JSON.parse(event.data) as { type?: string }
      if (message.type === 'ready') {
        setStatus('streaming')
        sendFrame()
      } else if (message.type === 'frame_received') {
        setFramesSent((count) => count + 1)
        // Wait for the backend acknowledgement before capturing the next frame.
        timerRef.current = window.setTimeout(sendFrame, 100)
      }
    }

    socket.onerror = () => {
      setStatus('error')
      socket.close()
    }
    socket.onclose = (event) => {
      socketRef.current = null
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current)
        timerRef.current = null
      }
      setStatus((current) => (current === 'error' || event.code !== 1000 ? 'error' : 'idle'))
    }
  }, [videoRef])

  useEffect(
    () => () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current)
      socketRef.current?.close()
      socketRef.current = null
    },
    [],
  )

  return { start, stop, status, framesSent }
}
