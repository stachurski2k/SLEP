import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { getDataset, getGestureClasses, getGestureTypes, uploadRecording } from '../actions'
import type { GestureClass, GestureType } from '../actions'
import RecordingReview from '../components/RecordingReview'
import type { TrimRange } from '../components/RecordingReview'
import { isRecordingSupported, useVideoRecorder } from '../components/VideoRecorder.hook'
import { getDatasetVideosPath, routes } from '../routes'
import type { DatasetRouteState } from '../routes'
import RouteState from '../ui/RouteState'
import {
  fieldControlClass,
  fieldLabelClass,
  panelClass,
  panelLabelClass,
  primaryButtonClass,
  secondaryButtonClass,
  summaryPillClass,
} from '../ui/classes'

type RecordingSettings = {
  gestureClassId: number | null
  gestureTypeId: number | null
  countdownSeconds: number
  durationSeconds: number
}

const SETTINGS_STORAGE_KEY = 'slep.recording-settings'
const DEFAULT_SETTINGS: RecordingSettings = {
  gestureClassId: null,
  gestureTypeId: null,
  countdownSeconds: 3,
  durationSeconds: 3,
}
const COUNTDOWN_RANGE = { min: 0, max: 10 }
const DURATION_RANGE = { min: 1, max: 30 }

function loadSettings(): RecordingSettings {
  try {
    const stored = localStorage.getItem(SETTINGS_STORAGE_KEY)
    return stored ? { ...DEFAULT_SETTINGS, ...JSON.parse(stored) } : DEFAULT_SETTINGS
  } catch {
    return DEFAULT_SETTINGS
  }
}

function buildRecordingName(className: string) {
  const timestamp = new Date().toISOString().slice(0, 19).replace('T', '_').replaceAll(':', '-')
  return `${className.trim().replace(/\s+/g, '-')}_${timestamp}`
}

function clamp(value: number, { min, max }: { min: number; max: number }) {
  return Number.isFinite(value) ? Math.min(Math.max(Math.round(value), min), max) : min
}

export default function RecordVideoPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { datasetId } = useParams()
  const parsedDatasetId = Number(datasetId)
  const routeState = location.state as DatasetRouteState | null
  const routeDataset =
    routeState?.dataset?.id === parsedDatasetId ? routeState.dataset : null

  const [fetchedDatasetName, setFetchedDatasetName] = useState<string | null>(null)
  const [gestureClasses, setGestureClasses] = useState<GestureClass[]>([])
  const [gestureTypes, setGestureTypes] = useState<GestureType[]>([])
  const [settings, setSettings] = useState(loadSettings)
  // Trim is tied to the recording it was set for; a new take starts untrimmed.
  const [trimState, setTrimState] = useState<{ url: string; range: TrimRange } | null>(null)
  const [isUploading, setIsUploading] = useState(false)
  const {
    previewRef,
    cameraStatus,
    cameraError,
    retryCamera,
    phase,
    countdown,
    elapsedSeconds,
    recording,
    start,
    discard,
  } = useVideoRecorder()

  const datasetName = routeDataset?.name ?? fetchedDatasetName ?? `Dataset #${parsedDatasetId}`
  const selectedClass = gestureClasses.find((item) => item.id === settings.gestureClassId)
  const selectedType = gestureTypes.find((item) => item.id === settings.gestureTypeId)
  const isBusy = phase === 'countdown' || phase === 'recording' || isUploading
  const trim: TrimRange | null = recording
    ? trimState?.url === recording.url
      ? trimState.range
      : { start: 0, end: recording.durationSeconds }
    : null
  const canRecord =
    cameraStatus === 'ready' &&
    phase === 'ready' &&
    Boolean(selectedClass) &&
    Boolean(selectedType)

  useEffect(() => {
    if (routeDataset || !Number.isInteger(parsedDatasetId)) return
    void getDataset(parsedDatasetId)
      .then((dataset) => setFetchedDatasetName(dataset.name))
      .catch(() => toast.error('Unable to load dataset'))
  }, [routeDataset, parsedDatasetId])

  useEffect(() => {
    void Promise.all([getGestureClasses(), getGestureTypes()])
      .then(([classes, types]) => {
        setGestureClasses(classes)
        setGestureTypes(types)
      })
      .catch(() => toast.error('Unable to load gesture classes and types'))
  }, [])

  useEffect(() => {
    try {
      localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings))
    } catch {
      // Storage unavailable (private mode); settings just won't be remembered.
    }
  }, [settings])

  if (!Number.isInteger(parsedDatasetId)) {
    return <RouteState title="Invalid dataset" description="The dataset ID in the URL is not valid." variant="error" />
  }

  const updateSettings = (patch: Partial<RecordingSettings>) =>
    setSettings((current) => ({ ...current, ...patch }))

  const backToDataset = () =>
    navigate(getDatasetVideosPath(parsedDatasetId), {
      state: routeDataset ? ({ dataset: routeDataset } satisfies DatasetRouteState) : undefined,
    })

  const handleAccept = async () => {
    if (isUploading || !recording || !trim || !selectedClass || !selectedType) return
    setIsUploading(true)
    try {
      const name = buildRecordingName(selectedClass.name)
      const extension = recording.mimeType.includes('mp4') ? 'mp4' : 'webm'
      await uploadRecording({
        video: recording.blob,
        filename: `${name}.${extension}`,
        video_name: name,
        video_description: 'Browser recording',
        dataset_id: parsedDatasetId,
        gesture_class_id: selectedClass.id,
        gesture_type_id: selectedType.id,
        clip_start_seconds: Number(trim.start.toFixed(3)),
        clip_end_seconds: Number(trim.end.toFixed(3)),
        duration_seconds: Number(recording.durationSeconds.toFixed(3)),
      })
      toast.success(`Saved ${name}. It will appear in the dataset after processing.`)
      discard()
    } catch {
      toast.error('Unable to save the recording')
    } finally {
      setIsUploading(false)
    }
  }

  const progress = Math.min(elapsedSeconds / settings.durationSeconds, 1)

  return (
    <section className="grid gap-[18px]">
      <div className={`${panelClass} lg:grid lg:grid-cols-[minmax(0,1fr)_320px] lg:items-start`}>
        <div className="min-w-0 p-[18px]">
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div>
              <p className={panelLabelClass}>Record video</p>
              <h2 className="mt-1.5 mb-0 text-[1.15rem] font-semibold text-[#f5f7fb] [overflow-wrap:anywhere]">
                {datasetName}
              </h2>
            </div>
            <div className="flex flex-wrap gap-2">
              <span className={summaryPillClass}>{selectedClass?.name ?? 'No class'}</span>
              <span className={summaryPillClass}>{selectedType?.name ?? 'No type'}</span>
            </div>
          </div>

          {/* Live preview stays mounted (only hidden) so the camera keeps running between takes.
              Width is capped so a 16:9 preview stays within ~42% of the viewport height. */}
          <div
            className={`relative mx-auto mt-4 w-full max-w-[min(760px,74.7vh)] overflow-hidden rounded-[18px] border border-slate-200/10 bg-[#02050b] ${
              phase === 'review' ? 'hidden' : ''
            }`}
          >
            <video
              ref={previewRef}
              className="block aspect-video w-full -scale-x-100 bg-black object-cover"
              autoPlay
              muted
              playsInline
            />

            {!isRecordingSupported() ? (
              <StageMessage
                title="Camera unavailable"
                description="Recording needs HTTPS (or localhost) and a browser with camera and MediaRecorder support."
              />
            ) : cameraStatus === 'starting' ? (
              <StageMessage title="Starting camera..." />
            ) : cameraStatus === 'error' ? (
              <StageMessage title="Camera unavailable" description={cameraError ?? undefined}>
                <button className={`${secondaryButtonClass} mt-4`} type="button" onClick={retryCamera}>
                  Retry
                </button>
              </StageMessage>
            ) : null}

            {phase === 'countdown' ? (
              <div className="absolute inset-0 grid place-items-center bg-black/35">
                <span className="text-[6rem] leading-none font-bold text-[#f5f7fb] drop-shadow-[0_6px_24px_rgba(0,0,0,0.6)]">
                  {countdown}
                </span>
              </div>
            ) : null}

            {phase === 'recording' ? (
              <>
                <span className="absolute top-3 left-3 inline-flex items-center gap-2 rounded-full bg-black/60 px-3 py-1 text-sm font-semibold text-rose-200">
                  <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-rose-500" />
                  REC {elapsedSeconds.toFixed(1)} / {settings.durationSeconds}s
                </span>
                <div className="absolute inset-x-0 bottom-0 h-1.5 bg-black/50">
                  <div className="h-full bg-rose-500" style={{ width: `${progress * 100}%` }} />
                </div>
              </>
            ) : null}
          </div>

          {phase === 'review' && recording && trim ? (
            <div className="mt-4">
              <RecordingReview
                key={recording.url}
                recording={recording}
                trim={trim}
                disabled={isUploading}
                onTrimChange={(range) => setTrimState({ url: recording.url, range })}
                onAccept={() => void handleAccept()}
              />
            </div>
          ) : null}
        </div>

        <aside
          className="grid gap-4 border-t border-slate-400/10 bg-[#070b12]/20 p-[18px] lg:border-t-0 lg:border-l"
          aria-label="Recording settings"
        >
          <p className={panelLabelClass}>Settings</p>

          <label className="grid gap-2">
            <span className={fieldLabelClass}>Gesture class</span>
            <select
              className={fieldControlClass}
              value={selectedClass?.id ?? ''}
              disabled={isBusy}
              onChange={(event) => updateSettings({ gestureClassId: Number(event.target.value) || null })}
            >
              <option value="">Select class</option>
              {gestureClasses.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>

          <label className="grid gap-2">
            <span className={fieldLabelClass}>Gesture type</span>
            <select
              className={fieldControlClass}
              value={selectedType?.id ?? ''}
              disabled={isBusy}
              onChange={(event) => updateSettings({ gestureTypeId: Number(event.target.value) || null })}
            >
              <option value="">Select type</option>
              {gestureTypes.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>

          <div className="grid grid-cols-2 gap-3">
            <label className="grid gap-2">
              <span className={fieldLabelClass}>Countdown (s)</span>
              <input
                className={fieldControlClass}
                type="number"
                min={COUNTDOWN_RANGE.min}
                max={COUNTDOWN_RANGE.max}
                value={settings.countdownSeconds}
                disabled={isBusy}
                onChange={(event) =>
                  updateSettings({ countdownSeconds: clamp(event.target.valueAsNumber, COUNTDOWN_RANGE) })
                }
              />
            </label>
            <label className="grid gap-2">
              <span className={fieldLabelClass}>Duration (s)</span>
              <input
                className={fieldControlClass}
                type="number"
                min={DURATION_RANGE.min}
                max={DURATION_RANGE.max}
                value={settings.durationSeconds}
                disabled={isBusy}
                onChange={(event) =>
                  updateSettings({ durationSeconds: clamp(event.target.valueAsNumber, DURATION_RANGE) })
                }
              />
            </label>
          </div>

          {phase === 'review' ? (
            <div className="grid grid-cols-2 gap-2.5">
              <button className={secondaryButtonClass} type="button" disabled={isUploading} onClick={discard}>
                Reject
              </button>
              <button
                className={primaryButtonClass}
                type="button"
                disabled={isUploading || !selectedClass || !selectedType}
                onClick={() => void handleAccept()}
              >
                {isUploading ? 'Saving...' : 'Accept'}
              </button>
            </div>
          ) : (
            <button
              className={primaryButtonClass}
              type="button"
              disabled={!canRecord}
              onClick={() => start(settings.countdownSeconds, settings.durationSeconds)}
            >
              {phase === 'countdown'
                ? 'Get ready...'
                : phase === 'recording'
                  ? 'Recording...'
                  : 'Record'}
            </button>
          )}
          {!selectedClass || !selectedType ? (
            <p className="m-0 text-sm text-[#738099]">Select a gesture class and type to start recording.</p>
          ) : null}
          {phase === 'review' ? (
            <p className="m-0 text-sm leading-relaxed text-[#738099]">
              Space play/pause · A/D or ←/→ frame · Q/E set start/end · Enter accept
            </p>
          ) : null}
        </aside>
      </div>

      <div className="flex justify-end gap-2.5 max-[720px]:grid">
        <button
          className={`${secondaryButtonClass} max-[720px]:w-full`}
          type="button"
          disabled={isBusy}
          onClick={backToDataset}
        >
          Back to Dataset
        </button>
        <button
          className={`${secondaryButtonClass} max-[720px]:w-full`}
          type="button"
          disabled={isBusy}
          onClick={() => navigate(routes.datasets)}
        >
          All Datasets
        </button>
      </div>
    </section>
  )
}

function StageMessage({
  title,
  description,
  children,
}: {
  title: string
  description?: string
  children?: ReactNode
}) {
  return (
    <div className="absolute inset-0 grid place-items-center bg-[#02050b]/90 p-6 text-center">
      <div>
        <p className="m-0 text-lg font-semibold text-[#f5f7fb]">{title}</p>
        {description ? <p className="mt-2 mb-0 text-sm text-[#a8b0c3]">{description}</p> : null}
        {children}
      </div>
    </div>
  )
}
