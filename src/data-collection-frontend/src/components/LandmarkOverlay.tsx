import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'
import { drawLandmarkFrame, frameIndexAt } from '../landmarks'
import type { ContentRect, FrameTimes, LandmarkFrames, LandmarkLayerId } from '../landmarks'

type LandmarkOverlayProps = {
  // Loaded by useVideoLandmarks; null while loading or when the video has none.
  frames: LandmarkFrames | null
  frameTimes: FrameTimes
  layers: LandmarkLayerId[]
  videoRef: RefObject<HTMLVideoElement | null>
}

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
export default function LandmarkOverlay({ frames, frameTimes, layers, videoRef }: LandmarkOverlayProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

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

      if (!frames || layers.length === 0 || !video.videoWidth) {
        return
      }
      drawLandmarkFrame(
        context,
        frames,
        frameIndexAt(frameTimes, mediaTime),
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
  }, [frameTimes, frames, layers, videoRef])

  return (
    <canvas
      ref={canvasRef}
      className="pointer-events-none absolute top-0 left-0 h-full w-full"
      aria-hidden="true"
    />
  )
}
