import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent, MouseEvent, SyntheticEvent } from 'react'
import { toast } from 'sonner'
import {
  createVideoClip,
  getDownloadUrl,
  getGestureClasses,
  getGestureTypes,
} from '../actions'
import type { GestureClass, GestureType, Video } from '../actions'
import { LANDMARK_LAYER_IDS, frameIndexAt, frameStart } from '../landmarks'
import type { FrameTimes, LandmarkLayerId } from '../landmarks'

// Only for videos whose frame rate the import could not determine.
export const MIN_ZOOM = 80
export const MAX_ZOOM = 320
export const TIMELINE_PADDING = 24

const SELECTED_GESTURE_CLASS_CACHE_KEY = 'videoEditor.selectedGestureClassId'
const SELECTED_GESTURE_TYPE_CACHE_KEY = 'videoEditor.selectedGestureTypeId'
const LANDMARK_LAYERS_CACHE_KEY = 'videoEditor.landmarkLayers'
const DEFAULT_LANDMARK_LAYERS: LandmarkLayerId[] = ['pose', 'hands']

type VideoAsset = {
  url: string
  name: string
  filepath: string
}

type ClipPointMarker = {
  id: 'start' | 'end'
  label: string
  frameIndex: number
  left: number
}

type RulerMark = {
  second: number
  left: number
  label: string
}

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max)
}

function formatTime(seconds: number) {
  if (!Number.isFinite(seconds)) {
    return '00:00:00'
  }

  const totalSeconds = Math.max(0, seconds)
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const secs = Math.floor(totalSeconds % 60)

  return [hours, minutes, secs]
    .map((part) => part.toString().padStart(2, '0'))
    .join(':')
}

// Time with milliseconds and the frame shown then (frames are not evenly spaced in every video).
function formatFrameTime(seconds: number, frameIndex: number) {
  const safeSeconds = Number.isFinite(seconds) ? Math.max(0, seconds) : 0
  const milliseconds = Math.floor((safeSeconds % 1) * 1000)

  return `${formatTime(safeSeconds)}.${milliseconds.toString().padStart(3, '0')} · frame ${frameIndex}`
}

function getRulerStep(zoom: number) {
  if (zoom >= 260) return 1
  if (zoom >= 180) return 2
  if (zoom >= 120) return 5
  return 10
}

function shouldIgnoreHotkey(event: KeyboardEvent) {
  const target = event.target

  if (!(target instanceof HTMLElement)) {
    return false
  }

  return (
    target.isContentEditable ||
    target.closest(
      'a, button, input, select, textarea, [role="button"], [role="link"]',
    ) !== null
  )
}

function formatFps(fps: number) {
  return Number(fps.toFixed(2)).toString()
}

function readCachedLandmarkLayers(): LandmarkLayerId[] {
  // null: never saved; '' means the user turned every layer off.
  const cached =
    typeof window === 'undefined'
      ? null
      : window.localStorage.getItem(LANDMARK_LAYERS_CACHE_KEY)
  if (cached === null) {
    return DEFAULT_LANDMARK_LAYERS
  }

  return cached
    .split(',')
    .filter((layer): layer is LandmarkLayerId =>
      LANDMARK_LAYER_IDS.includes(layer as LandmarkLayerId),
    )
}

function formatFrameIndex(frameIndex: number | null) {
  return frameIndex === null ? 'Not set' : frameIndex.toString()
}

function readCachedValue(key: string) {
  if (typeof window === 'undefined') {
    return ''
  }

  return window.localStorage.getItem(key) ?? ''
}

// frameTimes: when each landmark row (video frame) is shown, from useVideoLandmarks.
export function useVideoEditor(video: Video | null, frameTimes: FrameTimes) {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const timelineRef = useRef<HTMLDivElement | null>(null)
  const [loadedAsset, setLoadedAsset] = useState<VideoAsset | null>(null)
  const [failedVideoPath, setFailedVideoPath] = useState<string | null>(null)
  const [isPlaying, setIsPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [duration, setDuration] = useState(0)
  const [zoom, setZoom] = useState(140)
  const [startFrameIndex, setStartFrameIndex] = useState<number | null>(null)
  const [endFrameIndex, setEndFrameIndex] = useState<number | null>(null)
  const [gestureClasses, setGestureClasses] = useState<GestureClass[]>([])
  const [gestureTypes, setGestureTypes] = useState<GestureType[]>([])
  const [selectedGestureClassId, setSelectedGestureClassId] = useState(() =>
    readCachedValue(SELECTED_GESTURE_CLASS_CACHE_KEY),
  )
  const [selectedGestureTypeId, setSelectedGestureTypeId] = useState(() =>
    readCachedValue(SELECTED_GESTURE_TYPE_CACHE_KEY),
  )
  const [isSavingClip, setIsSavingClip] = useState(false)
  const [clipsRefreshKey, setClipsRefreshKey] = useState(0)
  const [landmarkLayers, setLandmarkLayers] = useState(readCachedLandmarkLayers)

  const asset =
    video && loadedAsset?.filepath === video.filepath ? loadedAsset : null
  const activeDuration = asset ? duration : 0
  const activeCurrentTime = asset ? currentTime : 0
  const maxFrameIndex = frameTimes.times
    ? Math.max(0, frameTimes.times.length - 1)
    : Math.max(0, Math.floor(activeDuration * frameTimes.fps))
  const timelineWidth = Math.max(
    activeDuration * zoom + TIMELINE_PADDING * 2,
    720,
  )
  const clipWidth = Math.max(activeDuration * zoom, 120)
  const markerOffset = TIMELINE_PADDING + activeCurrentTime * zoom
  const isVideoLoading =
    Boolean(video) &&
    loadedAsset?.filepath !== video?.filepath &&
    failedVideoPath !== video?.filepath

  const rulerMarks = useMemo<RulerMark[]>(() => {
    if (!activeDuration || !Number.isFinite(activeDuration)) {
      return []
    }

    const step = getRulerStep(zoom)
    const marks = []
    for (let second = 0; second <= Math.ceil(activeDuration); second += step) {
      marks.push({
        second,
        left: TIMELINE_PADDING + second * zoom,
        label: formatTime(second),
      })
    }
    return marks
  }, [activeDuration, zoom])

  const clipPointMarkers = useMemo<ClipPointMarker[]>(
    () =>
      [
        { id: 'start', label: 'Start', frameIndex: startFrameIndex },
        { id: 'end', label: 'End', frameIndex: endFrameIndex },
      ]
        .filter(
          (point): point is {
            id: 'start' | 'end'
            label: string
            frameIndex: number
          } => point.frameIndex !== null,
        )
        .map((point) => ({
          ...point,
          left: TIMELINE_PADDING + frameStart(frameTimes, point.frameIndex) * zoom,
        })),
    [endFrameIndex, frameTimes, startFrameIndex, zoom],
  )

  const clipSelection = useMemo(() => {
    if (startFrameIndex === null || endFrameIndex === null) {
      return null
    }

    const firstFrame = Math.min(startFrameIndex, endFrameIndex)
    const lastFrame = Math.max(startFrameIndex, endFrameIndex)

    const firstStart = frameStart(frameTimes, firstFrame)
    return {
      left: TIMELINE_PADDING + firstStart * zoom,
      width: Math.max((frameStart(frameTimes, lastFrame) - firstStart) * zoom, 2),
    }
  }, [endFrameIndex, frameTimes, startFrameIndex, zoom])

  const resetPlaybackState = useCallback(() => {
    setCurrentTime(0)
    setDuration(0)
    setIsPlaying(false)
  }, [])

  const handleTimelineSeek = (event: MouseEvent<HTMLDivElement>) => {
    if (!videoRef.current || !duration) {
      return
    }

    const bounds = event.currentTarget.getBoundingClientRect()
    const rawX = event.clientX - bounds.left + event.currentTarget.scrollLeft
    const nextTime = clamp((rawX - TIMELINE_PADDING) / zoom, 0, duration)

    videoRef.current.currentTime = nextTime
    setCurrentTime(nextTime)
  }

  const togglePlayback = useCallback(async () => {
    if (!videoRef.current || !asset) {
      return
    }

    if (videoRef.current.paused) {
      await videoRef.current.play()
      setIsPlaying(true)
      return
    }

    videoRef.current.pause()
    setIsPlaying(false)
  }, [asset])

  // Shows the frame: the middle of its time span, so float error cannot land on a neighbour.
  const seekToFrame = useCallback(
    (frameIndex: number) => {
      if (!videoRef.current || !duration) {
        return
      }

      const start = frameStart(frameTimes, frameIndex)
      const nextTime = clamp((start + frameStart(frameTimes, frameIndex + 1)) / 2, 0, duration)
      videoRef.current.currentTime = nextTime
      setCurrentTime(nextTime)
    },
    [duration, frameTimes],
  )

  // Moves to the previous or next frame by the frame times, so no frame is skipped or repeated.
  const stepFrame = useCallback(
    (direction: 1 | -1) => {
      if (!videoRef.current || !duration) {
        return
      }

      videoRef.current.pause()
      setIsPlaying(false)
      const frameIndex = frameIndexAt(frameTimes, videoRef.current.currentTime)
      seekToFrame(clamp(frameIndex + direction, 0, maxFrameIndex))
    },
    [duration, frameTimes, maxFrameIndex, seekToFrame],
  )

  const getCurrentFrameIndex = useCallback(() => {
    const time = videoRef.current?.currentTime ?? activeCurrentTime

    return clamp(frameIndexAt(frameTimes, time), 0, maxFrameIndex)
  }, [activeCurrentTime, frameTimes, maxFrameIndex])

  const setClipPoint = useCallback(
    (point: 'start' | 'end') => {
      if (!asset) {
        return
      }

      const frameIndex = getCurrentFrameIndex()

      if (point === 'start') {
        setStartFrameIndex(frameIndex)
        return
      }

      setEndFrameIndex(frameIndex)
    },
    [asset, getCurrentFrameIndex],
  )

  const saveClip = useCallback(async () => {
    if (!video || !asset) {
      toast.error('Select a video before saving a clip')
      return
    }

    if (isSavingClip) {
      return
    }

    if (startFrameIndex === null) {
      toast.error('Set clip start point')
      return
    }

    if (endFrameIndex === null) {
      toast.error('Set clip end point')
      return
    }

    if (endFrameIndex < startFrameIndex) {
      toast.error('Clip end point cannot be before start point')
      return
    }

    if (!selectedGestureClassId) {
      toast.error('Select gesture class')
      return
    }

    if (!selectedGestureTypeId) {
      toast.error('Select gesture type')
      return
    }

    setIsSavingClip(true)

    try {
      await createVideoClip(video.id, {
        start_frame_index: startFrameIndex,
        end_frame_index: endFrameIndex,
        gesture_class_id: Number(selectedGestureClassId),
        gesture_type_id: Number(selectedGestureTypeId),
      })
      setClipsRefreshKey((currentKey) => currentKey + 1)
      toast.success('Clip saved')
    } catch {
      toast.error('Unable to save clip')
    } finally {
      setIsSavingClip(false)
    }
  }, [
    asset,
    endFrameIndex,
    isSavingClip,
    selectedGestureClassId,
    selectedGestureTypeId,
    startFrameIndex,
    video,
  ])

  const toggleLandmarkLayer = useCallback((layer: LandmarkLayerId) => {
    setLandmarkLayers((currentLayers) =>
      currentLayers.includes(layer)
        ? currentLayers.filter((currentLayer) => currentLayer !== layer)
        : [...currentLayers, layer],
    )
  }, [])

  const handleSaveClip = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void saveClip()
  }

  const handleLoadedMetadata = (event: SyntheticEvent<HTMLVideoElement>) => {
    const elementDuration = event.currentTarget.duration
    // Normalized videos store their length. A browser recording imported before normalization
    // may store none, and the player reports Infinity (seeking past the end only yields the
    // part buffered so far, so the video would look cut); the length the worker measured is
    // used instead.
    setDuration(
      Number.isFinite(elementDuration) ? elementDuration : (video?.total_length_seconds ?? 0),
    )
    setCurrentTime(0)
  }

  const handleTimeUpdate = (event: SyntheticEvent<HTMLVideoElement>) => {
    setCurrentTime(event.currentTarget.currentTime)
  }

  useEffect(() => {
    let isCancelled = false

    void Promise.all([getGestureClasses(), getGestureTypes()])
      .then(([classes, types]) => {
        if (isCancelled) {
          return
        }

        setGestureClasses(classes)
        setGestureTypes(types)
      })
      .catch(() => {
        if (!isCancelled) {
          toast.error('Unable to load gesture options')
        }
      })

    return () => {
      isCancelled = true
    }
  }, [])

  useEffect(() => {
    setStartFrameIndex(null)
    setEndFrameIndex(null)
  }, [video?.id])

  useEffect(() => {
    window.localStorage.setItem(
      SELECTED_GESTURE_CLASS_CACHE_KEY,
      selectedGestureClassId,
    )
  }, [selectedGestureClassId])

  useEffect(() => {
    window.localStorage.setItem(
      SELECTED_GESTURE_TYPE_CACHE_KEY,
      selectedGestureTypeId,
    )
  }, [selectedGestureTypeId])

  useEffect(() => {
    window.localStorage.setItem(LANDMARK_LAYERS_CACHE_KEY, landmarkLayers.join(','))
  }, [landmarkLayers])

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (shouldIgnoreHotkey(event)) {
        return
      }

      const key = event.key.toLowerCase()

      if (key === 'a') {
        event.preventDefault()
        stepFrame(-1)
        return
      }

      if (key === ' ') {
        event.preventDefault()
        void togglePlayback()
        return
      }

      if (key === 'd') {
        event.preventDefault()
        stepFrame(1)
        return
      }

      if (key === 'q') {
        event.preventDefault()
        setClipPoint('start')
        return
      }

      if (key === 'e') {
        event.preventDefault()
        setClipPoint('end')
        return
      }

      if (key === 'enter') {
        event.preventDefault()
        void saveClip()
      }
    }

    window.addEventListener('keydown', handleKeyDown)

    return () => {
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [saveClip, setClipPoint, stepFrame, togglePlayback])

  useEffect(() => {
    const timeline = timelineRef.current
    if (!timeline || !activeDuration) {
      return
    }

    const centerTarget = markerOffset - timeline.clientWidth / 2
    const maxScroll = Math.max(0, timeline.scrollWidth - timeline.clientWidth)
    timeline.scrollLeft = clamp(centerTarget, 0, maxScroll)
  }, [activeDuration, markerOffset])

  useEffect(() => {
    if (!video) {
      return
    }

    if (
      loadedAsset?.filepath === video.filepath ||
      failedVideoPath === video.filepath
    ) {
      return
    }

    let isCancelled = false

    void getDownloadUrl({ s3_key: video.filepath })
      .then((response) => {
        if (isCancelled) {
          return
        }

        resetPlaybackState()
        setLoadedAsset({
          url: response.url,
          name: video.name,
          filepath: video.filepath,
        })
        setFailedVideoPath(null)
      })
      .catch(() => {
        if (isCancelled) {
          return
        }

        setFailedVideoPath(video.filepath)
        toast.error('Unable to open the selected video in the editor')
      })

    return () => {
      isCancelled = true
    }
  }, [failedVideoPath, loadedAsset?.filepath, resetPlaybackState, video])

  return {
    activeCurrentTime,
    asset,
    clipPointMarkers,
    clipSelection,
    clipsRefreshKey,
    clipWidth,
    currentFrameTimeLabel: formatFrameTime(
      activeCurrentTime,
      clamp(frameIndexAt(frameTimes, activeCurrentTime), 0, maxFrameIndex),
    ),
    endFrameLabel: formatFrameIndex(endFrameIndex),
    fpsLabel: formatFps(frameTimes.fps),
    gestureClasses,
    gestureTypes,
    handleLoadedMetadata,
    handleSaveClip,
    handleTimeUpdate,
    handleTimelineSeek,
    isPlaying,
    isSavingClip,
    isVideoLoading,
    landmarkLayers,
    markerOffset,
    rulerMarks,
    seekToFrame,
    selectedGestureClassId,
    selectedGestureTypeId,
    setClipPoint,
    setIsPlaying,
    setSelectedGestureClassId,
    setSelectedGestureTypeId,
    setZoom,
    startFrameLabel: formatFrameIndex(startFrameIndex),
    stepFrame,
    timelineRef,
    timelineWidth,
    toggleLandmarkLayer,
    togglePlayback,
    videoRef,
    zoom,
  }
}
