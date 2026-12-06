import { useEffect, useRef, useState } from 'react'
import type { PointerEvent as ReactPointerEvent } from 'react'
import type { Recording } from './VideoRecorder.hook'
import NextFrameIcon from './icons/NextFrameIcon'
import PauseIcon from './icons/PauseIcon'
import PlayIcon from './icons/PlayIcon'
import PreviousFrameIcon from './icons/PreviousFrameIcon'
import {
  primaryIconButtonClass,
  secondaryButtonClass,
  secondaryIconButtonClass,
  summaryPillClass,
} from '../ui/classes'

export type TrimRange = {
  start: number
  end: number
}

// Shortest clip the trim handles allow.
export const MIN_CLIP_SECONDS = 0.2
// Browser recordings have no reliable fps metadata; step by a nominal 30 fps frame.
const FRAME_STEP_SECONDS = 1 / 30

type DragTarget = 'seek' | 'start' | 'end'

type RecordingReviewProps = {
  recording: Recording
  trim: TrimRange
  disabled?: boolean
  onTrimChange: (trim: TrimRange) => void
  onAccept: () => void
}

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max)
}

function shouldIgnoreHotkey(event: KeyboardEvent) {
  const target = event.target
  return (
    target instanceof HTMLElement &&
    (target.isContentEditable ||
      target.closest('a, button, input, select, textarea, [role="button"], [role="slider"]') !== null)
  )
}

export default function RecordingReview({
  recording,
  trim,
  disabled = false,
  onTrimChange,
  onAccept,
}: RecordingReviewProps) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const trackRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<DragTarget | null>(null)
  // MediaRecorder webm reports an infinite duration until the browser scans it once.
  const isResolvingDurationRef = useRef(false)

  const [currentTime, setCurrentTime] = useState(0)
  const [isPlaying, setIsPlaying] = useState(false)
  const [loopClip, setLoopClip] = useState(true)

  const duration = recording.durationSeconds
  const toPercent = (seconds: number) => `${(clamp(seconds, 0, duration) / duration) * 100}%`

  const seek = (seconds: number) => {
    const video = videoRef.current
    if (!video) return
    const nextTime = clamp(seconds, 0, duration)
    video.currentTime = nextTime
    setCurrentTime(nextTime)
  }

  const pause = () => videoRef.current?.pause()

  const play = () => {
    const video = videoRef.current
    if (!video) return
    if (loopClip && (video.currentTime < trim.start || video.currentTime >= trim.end - 0.01)) {
      seek(trim.start)
    }
    void video.play().catch(() => undefined)
  }

  const togglePlayback = () => (videoRef.current?.paused ? play() : pause())

  const stepFrame = (direction: 1 | -1) => {
    pause()
    seek((videoRef.current?.currentTime ?? currentTime) + direction * FRAME_STEP_SECONDS)
  }

  const setStartAt = (seconds: number) =>
    onTrimChange({ start: clamp(seconds, 0, trim.end - MIN_CLIP_SECONDS), end: trim.end })

  const setEndAt = (seconds: number) =>
    onTrimChange({ start: trim.start, end: clamp(seconds, trim.start + MIN_CLIP_SECONDS, duration) })

  // Track the playhead and keep looped playback inside the clip.
  useEffect(() => {
    let frameId = 0
    const tick = () => {
      const video = videoRef.current
      if (video && !isResolvingDurationRef.current) {
        if (loopClip && !video.paused && video.currentTime >= trim.end) {
          video.currentTime = trim.start
        }
        setCurrentTime(Math.min(video.currentTime, duration))
      }
      frameId = requestAnimationFrame(tick)
    }
    frameId = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frameId)
  }, [loopClip, trim.start, trim.end, duration])

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (disabled || shouldIgnoreHotkey(event)) return
      const video = videoRef.current
      const time = video?.currentTime ?? 0
      const key = event.key.toLowerCase()
      const actions: Record<string, () => void> = {
        ' ': () => (video?.paused ? play() : pause()),
        a: () => stepFrame(-1),
        arrowleft: () => stepFrame(-1),
        d: () => stepFrame(1),
        arrowright: () => stepFrame(1),
        q: () => setStartAt(time),
        e: () => setEndAt(time),
        enter: onAccept,
      }
      const action = actions[key]
      if (!action) return
      event.preventDefault()
      action()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  })

  const handleLoadedMetadata = () => {
    const video = videoRef.current
    if (!video || Number.isFinite(video.duration)) return
    isResolvingDurationRef.current = true
    video.currentTime = Number.MAX_SAFE_INTEGER
  }

  const handleDurationChange = () => {
    const video = videoRef.current
    if (!video || !isResolvingDurationRef.current || !Number.isFinite(video.duration)) return
    isResolvingDurationRef.current = false
    video.currentTime = trim.start
  }

  const handleEnded = () => {
    if (loopClip) {
      seek(trim.start)
      play()
    }
  }

  const timeFromPointer = (event: ReactPointerEvent) => {
    const bounds = trackRef.current?.getBoundingClientRect()
    if (!bounds || bounds.width === 0) return 0
    return clamp(((event.clientX - bounds.left) / bounds.width) * duration, 0, duration)
  }

  const applyDrag = (target: DragTarget, seconds: number) => {
    if (target === 'start') {
      const start = clamp(seconds, 0, trim.end - MIN_CLIP_SECONDS)
      onTrimChange({ start, end: trim.end })
      seek(start)
    } else if (target === 'end') {
      const end = clamp(seconds, trim.start + MIN_CLIP_SECONDS, duration)
      onTrimChange({ start: trim.start, end })
      seek(end)
    } else {
      seek(seconds)
    }
  }

  const startDrag = (target: DragTarget) => (event: ReactPointerEvent) => {
    if (disabled || event.button !== 0) return
    event.stopPropagation()
    event.preventDefault()
    pause()
    dragRef.current = target
    trackRef.current?.setPointerCapture(event.pointerId)
    applyDrag(target, timeFromPointer(event))
  }

  const handlePointerMove = (event: ReactPointerEvent) => {
    if (dragRef.current) applyDrag(dragRef.current, timeFromPointer(event))
  }

  const endDrag = () => {
    dragRef.current = null
  }

  const rulerStep = duration <= 6 ? 0.5 : 1
  const rulerMarks = Array.from({ length: Math.floor(duration / rulerStep) + 1 }, (_, index) => index * rulerStep)

  return (
    <div className="grid gap-3">
      <video
        ref={videoRef}
        className="mx-auto block aspect-video max-h-[42vh] w-full rounded-[18px] border border-slate-200/10 bg-black object-contain"
        src={recording.url}
        muted
        playsInline
        preload="auto"
        onLoadedMetadata={handleLoadedMetadata}
        onDurationChange={handleDurationChange}
        onPlay={() => setIsPlaying(true)}
        onPause={() => setIsPlaying(false)}
        onEnded={handleEnded}
        onClick={togglePlayback}
      />

      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            className={primaryIconButtonClass}
            type="button"
            disabled={disabled}
            onClick={togglePlayback}
            aria-label={isPlaying ? 'Pause' : 'Play'}
            title="Play / pause (Space)"
          >
            {isPlaying ? <PauseIcon /> : <PlayIcon />}
          </button>
          <button
            className={secondaryIconButtonClass}
            type="button"
            disabled={disabled}
            onClick={() => stepFrame(-1)}
            aria-label="Previous frame"
            title="Previous frame (A / ←)"
          >
            <PreviousFrameIcon />
          </button>
          <button
            className={secondaryIconButtonClass}
            type="button"
            disabled={disabled}
            onClick={() => stepFrame(1)}
            aria-label="Next frame"
            title="Next frame (D / →)"
          >
            <NextFrameIcon />
          </button>

          <div className="h-8 w-px bg-slate-400/15 max-[720px]:hidden" />

          <button
            className={secondaryButtonClass}
            type="button"
            disabled={disabled}
            onClick={() => setStartAt(currentTime)}
            title="Set clip start at the playhead (Q)"
          >
            Set Start
          </button>
          <button
            className={secondaryButtonClass}
            type="button"
            disabled={disabled}
            onClick={() => setEndAt(currentTime)}
            title="Set clip end at the playhead (E)"
          >
            Set End
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className={`${summaryPillClass} cursor-pointer gap-2`}>
            <input
              type="checkbox"
              className="accent-emerald-400"
              checked={loopClip}
              onChange={(event) => setLoopClip(event.target.checked)}
            />
            Loop clip
          </label>
          <span className={`${summaryPillClass} [font-variant-numeric:tabular-nums]`}>
            {currentTime.toFixed(2)} / {duration.toFixed(2)} s
          </span>
        </div>
      </div>

      <div
        ref={trackRef}
        className={`relative h-[92px] touch-none select-none overflow-hidden rounded-[14px] border border-slate-400/10 bg-[linear-gradient(180deg,rgba(11,17,25,0.94),rgba(8,12,18,1))] ${
          disabled ? 'pointer-events-none opacity-60' : 'cursor-pointer'
        }`}
        onPointerDown={startDrag('seek')}
        onPointerMove={handlePointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        role="slider"
        aria-label="Playhead"
        aria-valuemin={0}
        aria-valuemax={duration}
        aria-valuenow={currentTime}
      >
        {rulerMarks.map((second) => (
          <div key={second} className="absolute top-0 bottom-0 w-px bg-white/8" style={{ left: toPercent(second) }}>
            {Number.isInteger(second) ? (
              <span className="absolute bottom-1 left-1.5 text-[0.68rem] text-[#738099]">{second}s</span>
            ) : null}
          </div>
        ))}

        {/* Recording strip: the part outside the clip is dimmed. */}
        <div className="absolute inset-x-0 top-[30px] h-[46px] bg-slate-400/10" />
        <div
          className="absolute top-[30px] h-[46px] border-y border-amber-200/50 bg-[linear-gradient(180deg,rgba(61,217,179,0.24),rgba(75,123,255,0.2))]"
          style={{ left: toPercent(trim.start), width: `calc(${toPercent(trim.end)} - ${toPercent(trim.start)})` }}
        />

        <TrimHandle side="start" left={toPercent(trim.start)} label={trim.start} onPointerDown={startDrag('start')} />
        <TrimHandle side="end" left={toPercent(trim.end)} label={trim.end} onPointerDown={startDrag('end')} />

        <div
          className="pointer-events-none absolute top-0 bottom-0 z-20 w-0.5 -translate-x-1/2 bg-orange-500"
          style={{ left: toPercent(currentTime) }}
        >
          <span className="absolute top-1 left-1/2 h-3 w-3 -translate-x-1/2 rotate-45 rounded-[3px] bg-orange-500" />
        </div>
      </div>

      <p className="m-0 text-sm text-[#738099] [font-variant-numeric:tabular-nums]">
        Clip <span className="text-[#f5f7fb]">{trim.start.toFixed(2)} s – {trim.end.toFixed(2)} s</span> (
        {(trim.end - trim.start).toFixed(2)} s). Drag the handles or click the timeline to move the playhead.
      </p>
    </div>
  )
}

function TrimHandle({
  side,
  left,
  label,
  onPointerDown,
}: {
  side: 'start' | 'end'
  left: string
  label: number
  onPointerDown: (event: ReactPointerEvent) => void
}) {
  const color = side === 'start' ? 'bg-emerald-300' : 'bg-sky-300'
  return (
    <div
      className="absolute top-[24px] bottom-[10px] z-10 w-5 -translate-x-1/2 cursor-ew-resize"
      style={{ left }}
      onPointerDown={onPointerDown}
      title={side === 'start' ? 'Drag to set clip start' : 'Drag to set clip end'}
    >
      <div className={`absolute inset-y-0 left-1/2 w-1.5 -translate-x-1/2 rounded-full ${color} shadow-[0_0_0_2px_rgba(8,12,18,0.9)]`} />
      <span
        className={`absolute -top-[22px] whitespace-nowrap rounded-full px-1.5 text-[0.66rem] font-semibold text-[#0a0e16] ${color} ${
          side === 'start' ? 'left-0' : 'right-0'
        }`}
      >
        {label.toFixed(2)}
      </span>
    </div>
  )
}
