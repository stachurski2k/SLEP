import { useCallback, useState } from 'react'
import { modelServiceUrl } from '../../api/client'

type StreamStatus = 'idle' | 'connecting' | 'streaming' | 'error'

function createFrameStreamUrl() {
  const baseUrl = modelServiceUrl.replace(/\/$/, '')
  const url = new URL(`${baseUrl}/api/v1/frames/stream`, window.location.origin)
  url.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return url.toString()
}

export function useFrameStream() {
  const [status, setStatus] = useState<StreamStatus>('idle')
  const testConnection = useCallback(() => {
    setStatus('connecting')
    const socket = new WebSocket(createFrameStreamUrl())
    socket.onmessage = (event: MessageEvent<string>) => {
      const message = JSON.parse(event.data) as { type?: string }
      if (message.type === 'ready') {
        socket.send(JSON.stringify({ type: 'connection_test', payload: 'playground' }))
      } else if (message.type === 'connection_test_ok') {
        setStatus('streaming')
        socket.close(1000)
      }
    }
    socket.onerror = () => setStatus('error')
    socket.onclose = (event) => {
      setStatus((current) => current === 'streaming' && event.code === 1000
        ? current
        : current === 'error' || event.code !== 1000 ? 'error' : 'idle')
    }
  }, [])
  return { testConnection, status }
}
