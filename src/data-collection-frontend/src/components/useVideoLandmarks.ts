import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { downloadLandmarksFile, getVideoLandmarks } from '../actions'
import type { Video } from '../actions'
import { frameTimesFromArray, isSupportedRowSize, parseNpy, parseNpyTimes } from '../landmarks'
import type { FrameTimes, LandmarkFrames } from '../landmarks'

export type LandmarkStatus = 'loading' | 'ready' | 'missing' | 'error'

// Frame rate assumed when the video has none (landmarks not computed yet).
const DEFAULT_FPS = 30

type LoadedLandmarks = {
  key: string
  status: LandmarkStatus
  frames: LandmarkFrames | null
  times: Float64Array | null
}

// The landmarks of the video and the times of its frames, loaded from S3.
// `version` changes when a recomputation replaced the files, which are then loaded again.
export function useVideoLandmarks(video: Video | null, version: number) {
  const key = video ? `${video.id}:${version}` : ''
  const [loaded, setLoaded] = useState<LoadedLandmarks | null>(null)
  const videoId = video?.id ?? null

  useEffect(() => {
    if (videoId === null) {
      return
    }
    let isCancelled = false

    void getVideoLandmarks(videoId)
      .then(async (landmarks) => {
        const landmark = landmarks[0]
        if (!landmark) {
          return { frames: null, times: null }
        }
        const [frames, times] = await Promise.all([
          downloadLandmarksFile(landmark.filepath).then(parseNpy),
          landmark.timestamps_filepath
            ? downloadLandmarksFile(landmark.timestamps_filepath).then(parseNpyTimes)
            : null,
        ])
        if (!isSupportedRowSize(frames.rowSize)) {
          throw new Error(`Unexpected landmarks row size ${frames.rowSize}`)
        }
        return { frames, times }
      })
      .then(({ frames, times }) => {
        if (!isCancelled) {
          setLoaded({ key, status: frames ? 'ready' : 'missing', frames, times })
        }
      })
      .catch(() => {
        if (!isCancelled) {
          setLoaded({ key, status: 'error', frames: null, times: null })
          toast.error('Unable to load landmarks of the video')
        }
      })

    return () => {
      isCancelled = true
    }
  }, [key, videoId])

  const current = loaded?.key === key ? loaded : null
  const fps = video && video.fps > 0 ? video.fps : DEFAULT_FPS
  const times = current?.times ?? null
  const frameTimes = useMemo<FrameTimes>(
    () => (times ? frameTimesFromArray(times, fps) : { times: null, fps }),
    [times, fps],
  )

  return {
    status: current?.status ?? 'loading',
    frames: current?.frames ?? null,
    frameTimes,
  }
}
