import { useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { toast } from 'sonner'
import { downloadLandmarksFile, getVideoLandmarks } from '../actions'
import {
  drawLandmarkFrame,
  frameIndexAt,
  isSupportedRowSize,
  parseNpy,
} from '../landmarks'
import type { ContentRect, LandmarkFrames, LandmarkLayerId } from '../landmarks'

type LandmarkOverlayProps = {
  videoId: number
  // Changes when a recomputation replaced the landmarks file, which is then loaded again.
  landmarksVersion: number
  fps: number
  layers: LandmarkLayerId[]
  videoRef: RefObject<HTMLVideoElement | null>
  onStatusChange?: (status: LandmarkStatus) => void
}

export type LandmarkStatus = 'loading' | 'ready' | 'missing' | 'error'

// Area of the element where the picture is drawn (object-contain letterboxes it), in canvas pixels.
function getContentRect(video: HTMLVideoElement, pixelRatio: number): ContentRect {
  const boxWidth = video.clientWidth
  const boxHeight = video.clientHeight
  const scale = Math.min(boxWidth / video.videoWidth, boxHeight / video.videoHeight)
  const width = video.videoWidth * scale
  const height = video.videoHeight * scale

  return {
    x: (video.clientLeft + (boxWidth - width) / 2) * pixelRatio,
    y: (video.clientTop + (boxHeight - height) / 2) * pixelRatio,
    width: width * pixelRatio,
    height: height * pixelRatio,
  }
}

// Draws the landmarks of the frame the video shows on a canvas laid over the video element.
export default function LandmarkOverlay({
  videoId,
  landmarksVersion,
  fps,
  layers,
  videoRef,
  onStatusChange,
}: LandmarkOverlayProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [frames, setFrames] = useState<LandmarkFrames | null>(null)
  const statusRef = useRef(onStatusChange)

  useEffect(() => {
    statusRef.current = onStatusChange
  }, [onStatusChange])

  useEffect(() => {
    let isCancelled = false
    statusRef.current?.('loading')

    void getVideoLandmarks(videoId)
      .then(async (landmarks) => {
        if (landmarks.length === 0) {
          return null
        }
        return parseNpy(await downloadLandmarksFile(landmarks[0].filepath))
      })
      .then((nextFrames) => {
        if (isCancelled) {
          return
        }
        if (nextFrames && !isSupportedRowSize(nextFrames.rowSize)) {
          throw new Error(`Unexpected landmarks row size ${nextFrames.rowSize}`)
        }
        setFrames(nextFrames)
        statusRef.current?.(nextFrames ? 'ready' : 'missing')
      })
      .catch(() => {
        if (!isCancelled) {
          statusRef.current?.('error')
          toast.error('Unable to load landmarks of the video')
        }
      })

    return () => {
      isCancelled = true
    }
  }, [videoId, landmarksVersion])

  useEffect(() => {
    const video = videoRef.current
    const canvas = canvasRef.current
    const context = canvas?.getContext('2d')
    if (!video || !canvas || !context) {
      return
    }

    let callbackId: number | null = null

    const draw = (mediaTime: number) => {
      const pixelRatio = window.devicePixelRatio || 1
      const width = Math.round(video.offsetWidth * pixelRatio)
      const height = Math.round(video.offsetHeight * pixelRatio)
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width
        canvas.height = height
      }
      context.clearRect(0, 0, width, height)

      if (!frames || layers.length === 0 || !video.videoWidth || fps <= 0) {
        return
      }
      drawLandmarkFrame(
        context,
        frames,
        frameIndexAt(mediaTime, fps),
        layers,
        getContentRect(video, pixelRatio),
        pixelRatio,
      )
    }

    // Called for every frame the video presents (also after a seek), with that frame's exact time.
    const onVideoFrame: VideoFrameRequestCallback = (_now, metadata) => {
      draw(metadata.mediaTime)
      callbackId = video.requestVideoFrameCallback(onVideoFrame)
    }
    const drawCurrentTime = () => draw(video.currentTime)

    callbackId = video.requestVideoFrameCallback(onVideoFrame)
    // Without a new frame (paused, resized, layers toggled) draw at the current position.
    drawCurrentTime()
    video.addEventListener('loadeddata', drawCurrentTime)
    video.addEventListener('seeked', drawCurrentTime)
    const resizeObserver = new ResizeObserver(drawCurrentTime)
    resizeObserver.observe(video)

    return () => {
      if (callbackId !== null) {
        video.cancelVideoFrameCallback(callbackId)
      }
      video.removeEventListener('loadeddata', drawCurrentTime)
      video.removeEventListener('seeked', drawCurrentTime)
      resizeObserver.disconnect()
    }
  }, [fps, frames, layers, videoRef])

  return (
    <canvas
      ref={canvasRef}
      className="pointer-events-none absolute top-0 left-0 h-full w-full"
      aria-hidden="true"
    />
  )
}
