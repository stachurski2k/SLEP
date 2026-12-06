import { useEffect, useRef } from 'react'
import type { Recording } from './VideoRecorder.hook'
import { fieldLabelClass } from '../ui/classes'

export type TrimRange = {
  start: number
  end: number
}

// Shortest clip the trim sliders allow.
export const MIN_CLIP_SECONDS = 0.2
const SLIDER_STEP = 0.05

type RecordingReviewProps = {
  recording: Recording
  trim: TrimRange
  disabled?: boolean
  onTrimChange: (trim: TrimRange) => void
}

export default function RecordingReview({
  recording,
  trim,
  disabled = false,
  onTrimChange,
}: RecordingReviewProps) {
  const videoRef = useRef<HTMLVideoElement>(null)
  // MediaRecorder webm has no duration (Infinity) until the browser scans it once.
  const isResolvingDurationRef = useRef(false)
  const duration = recording.durationSeconds

  // Loop playback inside the trimmed range.
  useEffect(() => {
    const video = videoRef.current
    if (!video) return

    video.currentTime = trim.start
    let frameId = 0
    const tick = () => {
      if (
        !isResolvingDurationRef.current &&
        (video.currentTime >= trim.end || video.currentTime < trim.start - SLIDER_STEP)
      ) {
        video.currentTime = trim.start
      }
      frameId = requestAnimationFrame(tick)
    }
    frameId = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frameId)
  }, [trim.start, trim.end])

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
    const video = videoRef.current
    if (!video) return
    video.currentTime = trim.start
    void video.play().catch(() => undefined)
  }

  const setStart = (value: number) =>
    onTrimChange({ start: Math.min(value, trim.end - MIN_CLIP_SECONDS), end: trim.end })
  const setEnd = (value: number) =>
    onTrimChange({ start: trim.start, end: Math.max(value, trim.start + MIN_CLIP_SECONDS) })

  return (
    <div className="grid gap-3">
      <video
        ref={videoRef}
        className="block aspect-video w-full bg-black"
        src={recording.url}
        autoPlay
        muted
        playsInline
        onLoadedMetadata={handleLoadedMetadata}
        onDurationChange={handleDurationChange}
        onEnded={handleEnded}
      />

      <div className="grid gap-3 px-[18px] pb-[18px]">
        <div className="relative h-2 rounded-full bg-slate-400/15">
          <div
            className="absolute inset-y-0 rounded-full bg-[linear-gradient(90deg,#3dd9b3,#4b7bff)]"
            style={{
              left: `${(trim.start / duration) * 100}%`,
              width: `${((trim.end - trim.start) / duration) * 100}%`,
            }}
          />
        </div>

        <TrimSlider
          label="Start"
          value={trim.start}
          max={duration}
          disabled={disabled}
          onChange={setStart}
        />
        <TrimSlider label="End" value={trim.end} max={duration} disabled={disabled} onChange={setEnd} />

        <p className="m-0 text-sm text-[#a8b0c3] [font-variant-numeric:tabular-nums]">
          Clip {trim.start.toFixed(2)} s – {trim.end.toFixed(2)} s ({(trim.end - trim.start).toFixed(2)} s of{' '}
          {duration.toFixed(2)} s)
        </p>
      </div>
    </div>
  )
}

function TrimSlider({
  label,
  value,
  max,
  disabled,
  onChange,
}: {
  label: string
  value: number
  max: number
  disabled: boolean
  onChange: (value: number) => void
}) {
  return (
    <label className="grid grid-cols-[56px_minmax(0,1fr)_64px] items-center gap-3">
      <span className={fieldLabelClass}>{label}</span>
      <input
        className="w-full accent-emerald-400"
        type="range"
        min={0}
        max={max}
        step={SLIDER_STEP}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.valueAsNumber)}
      />
      <span className="text-right text-sm text-[#a8b0c3] [font-variant-numeric:tabular-nums]">
        {value.toFixed(2)} s
      </span>
    </label>
  )
}
