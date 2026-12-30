import { useEffect, useEffectEvent, useMemo, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { fetchLessonDetails, fetchUnitDetails, validateExerciseAnswer } from '../../api/learning'
import { completeLessonProgress, startLessonProgress } from '../../api/progress'
import { recordDailyActivity } from '../../api/statistics'
import { panelClass, primaryButtonClass } from '../../components/ui/classes'
import { staticLessonLanguage } from '../../data/languages'
import { lessons as staticLessons } from '../../data/lessons'
import { routes } from '../../router/routes'
import type { LessonEntity, MediaAsset, SignLanguage } from '../../types/learning'
import type { GesturePrediction, Lesson as StaticLesson } from '../../types/lesson'
import type { LessonCompletionResult } from '../../types/progress'

import { parseMediaUrl } from '../../utils/media'
import { cameraProblem, cameraProblemMessage, cameraSupported, watchCameraPermission } from './camera'
import type { CameraProblem } from './camera'
import { useFrameStream } from './useFrameStream'

const attemptDurationMs = 30_000
const handsMissingMs = 5_000
// Po końcu filmu wzorcowego próba startuje sama po tym czasie.
const autoStartMs = 3_000
const feedbackDurationMs = 2_000

const secondaryButtonClass =
  'cursor-pointer rounded-xl border border-slate-400/25 bg-slate-400/10 px-5 py-3 text-sm font-semibold text-foreground transition hover:border-emerald-300/40 hover:bg-slate-400/15'

type SessionExercise = {
  id?: string
  content: string
  instructions: string
  // Tylko lekcje wbudowane: odpowiedź porównywana lokalnie.
  expectedLabel?: string
  points: number
  media: MediaAsset[]
}

function stopStream(stream: MediaStream | null) {
  stream?.getTracks().forEach((track) => track.stop())
}

export default function LessonPage() {
  const { lessonId } = useParams<{ lessonId: string }>()

  const staticLesson = useMemo(
    () => staticLessons.find((entry) => entry.id === lessonId),
    [lessonId],
  )

  const [isLoading, setIsLoading] = useState(!staticLesson)
  const [dynamicLesson, setDynamicLesson] = useState<LessonEntity | null>(null)
  // Język działu lekcji wybiera model w model-service.
  const [dynamicLanguage, setDynamicLanguage] = useState<SignLanguage>(staticLessonLanguage)

  useEffect(() => {
    let isMounted = true

    if (staticLesson || !lessonId) {
      return
    }

    const loadDynamic = async () => {
      try {
        const data = await fetchLessonDetails(lessonId)
        const unit = await fetchUnitDetails(data.unitId)
        if (isMounted) {
          setDynamicLanguage(unit.language)
          setDynamicLesson(data)
        }
      } catch {
        // Not found or network error
      } finally {
        if (isMounted) {
          setIsLoading(false)
        }
      }
    }

    void loadDynamic()
    return () => {
      isMounted = false
    }
  }, [lessonId, staticLesson])

  if (isLoading) {
    return (
      <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3">
        <span className="size-10 animate-spin rounded-full border-4 border-emerald-400 border-t-transparent" />
        <p className="text-sm text-muted">Loading lesson...</p>
      </div>
    )
  }

  if (staticLesson) {
    return <LessonSession key={staticLesson.id} staticLesson={staticLesson} language={staticLessonLanguage} />
  }

  if (dynamicLesson) {
    return <LessonSession key={dynamicLesson.id} dynamicLesson={dynamicLesson} language={dynamicLanguage} />
  }

  return <Navigate replace to={routes.lessons} />
}


// Lekcja zaczyna się od ekranu z podsumowaniem i podglądem kamery (kamera rusza od razu, żeby pierwsza
// próba nie czekała na zgodę przeglądarki). Ćwiczenie: najpierw wzorzec (film i opis), potem próba z kamerą. Próba kończy się poprawnym znakiem
// albo po 30 s pytaniem, czy powtórzyć próbę, czy wrócić do wzorca.
type Phase = 'intro' | 'example' | 'attempt' | 'correct' | 'stopped'
type StopReason = 'timeout' | 'camera' | 'error'

function hasExample(exercise: SessionExercise | undefined) {
  return Boolean(exercise && (exercise.media.length > 0 || exercise.instructions))
}

function displayGloss(label: string) {
  return label.trim().toLocaleUpperCase('pl')
}

function sameGloss(a: string, b: string) {
  return a.trim().toLocaleLowerCase('pl') === b.trim().toLocaleLowerCase('pl')
}

function LessonSession({
  staticLesson,
  dynamicLesson,
  language,
}: {
  staticLesson?: StaticLesson
  dynamicLesson?: LessonEntity
  language: SignLanguage
}) {
  const navigate = useNavigate()

  const lessonTitle = dynamicLesson ? dynamicLesson.title : staticLesson?.title || 'Lesson'

  const exercises: SessionExercise[] = useMemo(() => {
    if (dynamicLesson) {
      // Odpowiedzi ćwiczeń z bazy nie trafiają do przeglądarki; sprawdza je backend.
      return (dynamicLesson.exercises || []).map((ex) => ({
        id: ex.id,
        content: ex.content,
        instructions: ex.instructions?.trim() ?? '',
        points: ex.points,
        media: ex.media || [],
      }))
    }
    if (staticLesson) {
      return staticLesson.signs.map((sign) => ({
        content: `Show the sign: ${sign}`,
        instructions: '',
        expectedLabel: sign,
        points: 10,
        media: [],
      }))
    }
    return []
  }, [dynamicLesson, staticLesson])

  const videoRef = useRef<HTMLVideoElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  // Rośnie przy każdym końcu próby; odpowiedzi z wcześniejszej próby są pomijane.
  const generationRef = useRef(0)
  const pendingPredictionsRef = useRef(new Set<string>())
  const feedbackTimeoutRef = useRef<number | null>(null)
  const tickerRef = useRef<number | null>(null)
  const attemptStartedAtRef = useRef(0)
  const lastHandAtRef = useRef(0)
  const isMountedRef = useRef(false)
  const exampleVideoRef = useRef<HTMLVideoElement>(null)
  const countdownTimerRef = useRef<number | null>(null)

  const [exerciseIndex, setExerciseIndex] = useState(0)
  const [phase, setPhase] = useState<Phase>('intro')
  // Lekcję da się zacząć dopiero z działającą kamerą.
  const [cameraState, setCameraState] = useState<'starting' | 'ready' | 'failed'>(() =>
    cameraSupported() ? 'starting' : 'failed',
  )
  const [cameraIssue, setCameraIssue] = useState<CameraProblem>(() => (cameraSupported() ? 'other' : 'unsupported'))
  const [stopReason, setStopReason] = useState<StopReason>('timeout')
  const [secondsLeft, setSecondsLeft] = useState(attemptDurationMs / 1000)
  const [wrongGloss, setWrongGloss] = useState<string | null>(null)
  const [handsMissing, setHandsMissing] = useState(false)
  const [isComplete, setIsComplete] = useState(false)
  const [activeMediaIndex, setActiveMediaIndex] = useState(0)
  const [isMiniPlayerVisible, setIsMiniPlayerVisible] = useState(true)
  const [isExpandedModal, setIsExpandedModal] = useState(false)
  const [earnedPointsTotal, setEarnedPointsTotal] = useState(0)
  const [completionResult, setCompletionResult] = useState<LessonCompletionResult | null>(null)
  const [mediaLoadError, setMediaLoadError] = useState(false)
  const [countdown, setCountdown] = useState<number | null>(null)

  const currentExercise = exercises[exerciseIndex]
  const activeMedia = currentExercise?.media?.[activeMediaIndex]

  const { start, stop, status } = useFrameStream(
    (streamStatus, detail) => {
      if (streamStatus === 'streaming') {
        const now = performance.now()
        attemptStartedAtRef.current = now
        lastHandAtRef.current = now
        clearTicker()
        tickerRef.current = window.setInterval(tick, 250)
      } else if (streamStatus === 'error') {
        toast.error(detail ?? 'Connection to the gesture recognition service failed.')
        endAttempt('error')
      }
    },
    (prediction) => void evaluate(prediction),
    (handDetected) => {
      if (!handDetected) return
      lastHandAtRef.current = performance.now()
      setHandsMissing(false)
    },
  )

  function clearTicker() {
    if (tickerRef.current !== null) window.clearInterval(tickerRef.current)
    tickerRef.current = null
  }

  function tick() {
    const now = performance.now()
    const elapsed = now - attemptStartedAtRef.current
    setSecondsLeft(Math.max(0, Math.ceil((attemptDurationMs - elapsed) / 1000)))
    if (now - lastHandAtRef.current >= handsMissingMs) setHandsMissing(true)
    if (elapsed >= attemptDurationMs) endAttempt('timeout')
  }

  function endAttempt(reason: StopReason) {
    generationRef.current += 1
    clearTicker()
    stop()
    setStopReason(reason)
    setPhase('stopped')
  }

  async function enableCamera() {
    const stream =
      streamRef.current ??
      (await navigator.mediaDevices.getUserMedia({ video: true, audio: false }))
    if (!isMountedRef.current || !videoRef.current) {
      stopStream(stream)
      return null
    }
    // Dwa równoległe starty (np. podwójny efekt w trybie deweloperskim) nie zostawiają drugiej kamery.
    if (streamRef.current && streamRef.current !== stream) {
      stopStream(stream)
      return streamRef.current
    }
    streamRef.current = stream
    if (videoRef.current.srcObject !== stream) videoRef.current.srcObject = stream
    await videoRef.current.play()
    return isMountedRef.current ? stream : null
  }

  function cameraFailed(error: unknown) {
    setCameraIssue(cameraSupported() ? cameraProblem(error) : 'unsupported')
    setCameraState('failed')
  }

  function retryCamera() {
    if (!cameraSupported()) return
    setCameraState('starting')
    enableCamera()
      .then((stream) => {
        if (stream) setCameraState('ready')
      })
      .catch((error: unknown) => {
        if (isMountedRef.current) cameraFailed(error)
      })
  }

  async function startStreaming() {
    if (!cameraSupported()) {
      cameraFailed(null)
      endAttempt('camera')
      return
    }
    try {
      const stream = await enableCamera()
      if (stream) start(videoRef, language)
    } catch (error) {
      if (!isMountedRef.current) return
      cameraFailed(error)
      endAttempt('camera')
    }
  }

  function cancelCountdown() {
    if (countdownTimerRef.current !== null) window.clearInterval(countdownTimerRef.current)
    countdownTimerRef.current = null
    setCountdown(null)
  }

  // Koniec filmu wzorcowego (tylko pliki wideo; YouTube i Vimeo nie mówią stronie, kiedy się skończyły).
  function startCountdown() {
    cancelCountdown()
    const deadline = performance.now() + autoStartMs
    setCountdown(autoStartMs / 1000)
    countdownTimerRef.current = window.setInterval(() => {
      const left = Math.ceil((deadline - performance.now()) / 1000)
      if (left > 0) {
        setCountdown(left)
        return
      }
      cancelCountdown()
      beginAttempt()
    }, 200)
  }

  function watchAgain() {
    cancelCountdown()
    const video = exampleVideoRef.current
    if (!video) return
    video.currentTime = 0
    void video.play()
  }

  function selectMedia(index: number) {
    cancelCountdown()
    setActiveMediaIndex(index)
    setMediaLoadError(false)
  }

  function beginAttempt() {
    cancelCountdown()
    setWrongGloss(null)
    setHandsMissing(false)
    setSecondsLeft(attemptDurationMs / 1000)
    setPhase('attempt')
    void startStreaming()
  }

  function showExample() {
    setIsExpandedModal(false)
    setPhase('example')
  }

  function goToExercise(index: number) {
    setExerciseIndex(index)
    setActiveMediaIndex(0)
    setMediaLoadError(false)
    setIsMiniPlayerVisible(true)
    if (hasExample(exercises[index])) {
      setPhase('example')
    } else {
      beginAttempt()
    }
  }

  async function finishLesson(totalPoints: number) {
    stopStream(streamRef.current)
    streamRef.current = null
    if (dynamicLesson?.id) {
      try {
        const res = await completeLessonProgress(dynamicLesson.id, Math.max(totalPoints, 10))
        if (isMountedRef.current) setCompletionResult(res)
      } catch {
        // Ignore if offline
      }
    } else {
      await recordDailyActivity({ xp: Math.max(totalPoints, 10), lessonsCompleted: 1 }).catch(() => null)
    }
    if (isMountedRef.current) setIsComplete(true)
  }

  async function evaluate(prediction: GesturePrediction) {
    const exercise = currentExercise
    if (!exercise) return
    const generation = generationRef.current
    const predictionKey = `${generation}:${prediction.label}`
    if (pendingPredictionsRef.current.has(predictionKey)) return
    pendingPredictionsRef.current.add(predictionKey)
    let isCorrect = false
    try {
      if (exercise.id) {
        isCorrect = (await validateExerciseAnswer(exercise.id, prediction.label)).isCorrect
      } else if (exercise.expectedLabel) {
        isCorrect = sameGloss(prediction.label, exercise.expectedLabel)
      }
    } catch {
      if (isMountedRef.current && generation === generationRef.current) {
        toast.error('Could not validate the gesture. Please try again.')
        endAttempt('error')
      }
      return
    } finally {
      pendingPredictionsRef.current.delete(predictionKey)
    }
    if (!isMountedRef.current || generation !== generationRef.current) return
    if (!isCorrect) {
      setWrongGloss(displayGloss(prediction.label))
      return
    }

    generationRef.current += 1
    clearTicker()
    stop()
    const nextTotalPoints = earnedPointsTotal + exercise.points
    setEarnedPointsTotal(nextTotalPoints)
    setPhase('correct')
    feedbackTimeoutRef.current = window.setTimeout(() => {
      feedbackTimeoutRef.current = null
      if (exerciseIndex === exercises.length - 1) {
        void finishLesson(nextTotalPoints)
      } else {
        goToExercise(exerciseIndex + 1)
      }
    }, feedbackDurationMs)
  }

  function startLesson() {
    if (hasExample(exercises[0])) {
      setPhase('example')
    } else {
      beginAttempt()
    }
  }

  // Ekran startowy od razu włącza kamerę (bez strumienia do model-service).
  const openCamera = useEffectEvent(() => enableCamera())
  // Zgoda nadana później (ikona kamery w pasku adresu) włącza kamerę bez przeładowania strony.
  const onCameraGranted = useEffectEvent(() => {
    if (cameraState !== 'ready') retryCamera()
  })

  useEffect(() => {
    isMountedRef.current = true
    if (dynamicLesson?.id && exercises.length > 0) {
      void startLessonProgress(dynamicLesson.id).catch(() => {
        // Ignore if offline
      })
    }
    if (cameraSupported()) {
      openCamera()
        .then((stream) => {
          if (stream) setCameraState('ready')
        })
        .catch((error: unknown) => {
          if (isMountedRef.current) cameraFailed(error)
        })
    }
    const stopWatchingPermission = watchCameraPermission(onCameraGranted)
    return () => {
      stopWatchingPermission()
      isMountedRef.current = false
      generationRef.current += 1
      if (feedbackTimeoutRef.current !== null) window.clearTimeout(feedbackTimeoutRef.current)
      if (countdownTimerRef.current !== null) window.clearInterval(countdownTimerRef.current)
      if (tickerRef.current !== null) window.clearInterval(tickerRef.current)
      tickerRef.current = null
      stop()
      stopStream(streamRef.current)
      streamRef.current = null
    }
  }, [dynamicLesson?.id, exercises.length, stop])

  if (exercises.length === 0) {
    return (
      <section className="mx-auto grid min-h-[50vh] max-w-xl place-items-center py-16 text-center">
        <div className={`${panelClass} p-8`}>
          <div className="mx-auto grid size-16 place-items-center rounded-full bg-amber-400/10 text-3xl text-warning">
            !
          </div>
          <h3 className="mt-4 text-xl font-bold text-foreground">{lessonTitle}</h3>
          <p className="mt-2 text-sm text-muted">
            This lesson does not have any exercises assigned yet. Contact your administrator.
          </p>
          <button
            type="button"
            className={`${primaryButtonClass} mt-6`}
            onClick={() => navigate(routes.lessons)}
          >
            Back to lessons
          </button>
        </div>
      </section>
    )
  }

  if (isComplete) {
    return (
      <section className="mx-auto grid min-h-full max-w-xl place-items-center py-10 text-center">
        <div className={`${panelClass} p-8`}>
          <div className="mx-auto grid size-20 place-items-center rounded-full bg-emerald-300/15 text-4xl text-positive">
            ✓
          </div>
          <p className="mt-6 text-xs font-semibold tracking-[0.16em] text-accent uppercase">
            Lesson Complete · {lessonTitle}
          </p>
          <h2 className="mt-3 mb-0 text-3xl font-semibold text-foreground">Congratulations!</h2>
          <p className="mt-3 text-muted">
            You have successfully completed all {exercises.length} exercises. Session score:{' '}
            <strong className="font-bold text-positive">+{earnedPointsTotal} pts</strong>.
          </p>

          {completionResult && (
            <div className="mt-4 rounded-xl border border-slate-400/20 bg-foreground/[0.03] px-4 py-3 text-xs text-muted">
              {completionResult.isFirstCompletion ? (
                <span>
                  First-time completion bonus:{' '}
                  <strong className="text-warning">+{completionResult.earnedXp} XP</strong> awarded!
                  Total XP: <strong className="text-foreground">{completionResult.totalXp} XP</strong>
                </span>
              ) : (
                <span>
                  Repeat practice session completed! Total XP:{' '}
                  <strong className="text-foreground">{completionResult.totalXp} XP</strong>
                </span>
              )}
            </div>
          )}

          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              className={primaryButtonClass}
              onClick={() => navigate(routes.lessons)}
            >
              Back to lessons
            </button>
            <button
              type="button"
              className={secondaryButtonClass}
              onClick={() => navigate(routes.statistics)}
            >
              View Statistics
            </button>
          </div>
        </div>
      </section>
    )
  }

  const isIntro = phase === 'intro'
  const isAttempt = phase === 'attempt'
  const totalPoints = exercises.reduce((sum, exercise) => sum + exercise.points, 0)
  const lessonDescription = dynamicLesson?.description.trim() || staticLesson?.signs.join(' · ') || ''
  const isStreaming = isAttempt && status === 'streaming'
  const isFeedback = phase === 'correct'
  const canWatchExample = hasExample(currentExercise)

  // mini: miniatura w pętli podczas próby; example: duży wzorzec odtwarzany raz; full: okno powiększenia.
  const renderMediaContent = (mediaItem: MediaAsset, mode: 'mini' | 'example' | 'full') => {
    const parsed = parseMediaUrl(mediaItem.url)
    const isMini = mode === 'mini'
    const playOnce = mode === 'example'

    if (parsed.isYouTube || parsed.isVimeo) {
      return (
        <iframe
          src={parsed.embedUrl}
          title="Reference demonstration"
          className="h-full w-full border-0"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          allowFullScreen
        />
      )
    }

    if (mediaItem.type === 'video' || parsed.isDirectVideo) {
      return (
        <video
          key={mediaItem.url}
          ref={playOnce ? exampleVideoRef : undefined}
          src={mediaItem.url}
          autoPlay
          loop={!playOnce}
          muted
          playsInline
          controls={!isMini}
          onPlay={playOnce ? cancelCountdown : undefined}
          onEnded={playOnce ? startCountdown : undefined}
          onError={() => setMediaLoadError(true)}
          className={`h-full w-full ${isMini ? 'object-cover' : 'object-contain'}`}
        />
      )
    }

    return (
      <img
        key={mediaItem.url}
        src={mediaItem.url}
        alt="Reference sign"
        onError={() => setMediaLoadError(true)}
        className="h-full w-full object-contain"
      />
    )
  }

  const renderMediaError = (url: string) => (
    <div className="p-2 text-center text-xs text-subtle">
      <p className="m-0">Cannot stream media directly.</p>
      <a href={url} target="_blank" rel="noreferrer" className="text-positive underline">
        Open link ↗
      </a>
    </div>
  )

  const renderMediaSwitcher = (compact: boolean) =>
    currentExercise.media.length > 1 && (
      <div className={`flex items-center justify-center gap-1.5 ${compact ? 'bg-black/60 px-1 py-1' : 'mt-3'}`}>
        {currentExercise.media.map((m, idx) => (
          <button
            key={idx}
            type="button"
            onClick={() => selectMedia(idx)}
            className={`cursor-pointer rounded-lg font-semibold transition ${
              compact ? 'px-1.5 py-0.5 text-[0.65rem]' : 'px-2.5 py-1 text-xs'
            } ${
              activeMediaIndex === idx
                ? 'bg-emerald-400 text-black'
                : 'bg-foreground/10 text-muted hover:text-foreground'
            }`}
          >
            {m.type === 'video' ? '🎥' : '🖼️'} #{idx + 1}
          </button>
        ))}
      </div>
    )

  return (
    <section className="mx-auto w-full max-w-4xl py-2">
      {/* Top progress and back button */}
      <div className="mx-auto flex w-full items-center gap-4">
        <button
          type="button"
          className="grid size-10 cursor-pointer place-items-center rounded-xl border border-slate-400/15 bg-slate-400/5 text-xl text-muted transition hover:text-foreground"
          onClick={() => navigate(routes.lessons)}
          aria-label="Back to lessons"
        >
          ×
        </button>
        <div
          className="h-3 flex-1 overflow-hidden rounded-full bg-slate-400/10"
          role="progressbar"
          aria-label="Lesson progress"
          aria-valuemin={0}
          aria-valuemax={exercises.length}
          aria-valuenow={exerciseIndex + 1}
        >
          <div
            className="h-full rounded-full bg-[linear-gradient(90deg,#38c8a6,#4c78ff)] transition-[width] duration-500"
            style={{ width: `${((exerciseIndex + 1) / exercises.length) * 100}%` }}
          />
        </div>
        <span className="text-xs font-medium text-subtle">
          {exerciseIndex + 1} / {exercises.length}
        </span>
      </div>

      <div className="mt-6 text-center sm:mt-8">
        {isIntro ? (
          <>
            <p className="mt-0 mb-2 text-sm font-medium text-accent">
              {exercises.length} {exercises.length === 1 ? 'exercise' : 'exercises'} · up to{' '}
              <span className="text-warning">{totalPoints} pts</span>
            </p>
            <h2 className="mt-1 mb-2 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">{lessonTitle}</h2>
            {lessonDescription && <p className="mx-auto mt-0 mb-4 max-w-2xl text-sm text-muted">{lessonDescription}</p>}
          </>
        ) : (
          <>
            <p className="mt-0 mb-2 text-sm font-medium text-accent">
              {lessonTitle} · <span className="text-warning">+{currentExercise.points} pts</span>
            </p>
            {phase === 'example' ? (
              <p className="mt-0 mb-1 text-sm font-semibold text-muted">Watch the example first</p>
            ) : (
              <p className="mt-0 mb-1 text-sm font-semibold text-positive">Now it's your turn</p>
            )}
            <h2 className="mt-1 mb-4 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
              {currentExercise.content}
            </h2>
          </>
        )}

        {/* Lesson start: the exercise list and the start button come first; the camera is a small preview */}
        {isIntro && (
          <div className="mx-auto flex max-w-2xl flex-col gap-4">
            <ol className={`${panelClass} m-0 flex list-none flex-col gap-2.5 p-5 text-left`}>
              {exercises.map((exercise, index) => (
                <li key={exercise.id ?? index} className="flex items-center gap-3 text-base text-foreground">
                  <span className="grid size-7 shrink-0 place-items-center rounded-full bg-emerald-500/15 text-xs font-bold text-positive">
                    {index + 1}
                  </span>
                  <span className="min-w-0 flex-1">{exercise.content}</span>
                  {exercise.media.length > 0 && (
                    <span className="text-xs text-muted" title="Has an example">🎥</span>
                  )}
                </li>
              ))}
            </ol>
            <button
              type="button"
              className={`${primaryButtonClass} w-full py-5 text-xl disabled:cursor-not-allowed disabled:opacity-50`}
              onClick={startLesson}
              disabled={cameraState !== 'ready'}
            >
              Start lesson
            </button>
            {cameraState === 'failed' && (
              <p className="m-0 text-sm font-medium text-warning">The lesson needs a camera to check your signs.</p>
            )}
            <p className="mt-2 mb-0 text-xs font-semibold tracking-wide text-muted uppercase">Camera preview</p>
          </div>
        )}

        {/* Ten sam element przez całą lekcję (kamera zostaje podpięta); na ekranie startowym jest mały. */}
        <div
          data-theme="dark"
          className={`relative mx-auto aspect-video overflow-hidden border border-slate-400/30 bg-[radial-gradient(circle_at_center,rgba(74,119,255,0.16),transparent_45%),#0a1018] ${
            isIntro ? 'mt-2 w-full max-w-xs rounded-2xl shadow-lg' : 'w-full rounded-[28px] shadow-2xl'
          }`}
        >
          {/* Podgląd jak w lustrze; do model-service idą klatki bez odbicia, jak w treningu. */}
          <video
            ref={videoRef}
            className="absolute inset-0 h-full w-full -scale-x-100 object-cover"
            aria-label="Camera preview"
            autoPlay
            muted
            playsInline
          />

          {/* Lesson start: camera check before the first example */}
          {isIntro && (
            <>
              {cameraState !== 'ready' && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/50 p-3">
                  {cameraState === 'starting' ? (
                    <>
                      <span
                        className="size-8 animate-spin rounded-full border-4 border-foreground/20 border-t-emerald-300"
                        aria-hidden="true"
                      />
                      <span className="text-xs font-medium text-foreground">Starting camera…</span>
                    </>
                  ) : (
                    <>
                      <span className="text-xs font-medium text-foreground">{cameraProblemMessage[cameraIssue]}</span>
                      {cameraIssue !== 'unsupported' && (
                        <button
                          type="button"
                          className="cursor-pointer rounded-lg bg-foreground/15 px-3 py-1 text-xs font-semibold text-foreground transition hover:bg-foreground/25"
                          onClick={retryCamera}
                        >
                          Try again
                        </button>
                      )}
                    </>
                  )}
                </div>
              )}
              {cameraState === 'ready' && (
                <div className="absolute inset-x-2 bottom-2 flex justify-center">
                  <p className="m-0 rounded-xl bg-black/60 px-3 py-1.5 text-[0.7rem] font-semibold text-foreground backdrop-blur-sm">
                    Keep your hands and upper body in view
                  </p>
                </div>
              )}
            </>
          )}

          {/* Step 1: the example in full size instead of the camera */}
          {phase === 'example' && (
            <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-black">
              {activeMedia ? (
                mediaLoadError ? renderMediaError(activeMedia.url) : renderMediaContent(activeMedia, 'example')
              ) : (
                <p className="m-0 px-6 text-sm text-muted">No example video for this sign. Read the description below.</p>
              )}
              {countdown !== null && (
                <div className="absolute inset-0 z-10 grid place-items-center bg-black/60 p-4">
                  <div className="flex flex-col items-center gap-3" role="status" aria-live="polite">
                    <p className="m-0 text-2xl font-bold text-foreground sm:text-3xl">
                      Your turn in <span className="tabular-nums">{countdown}</span>…
                    </p>
                    <button type="button" className={secondaryButtonClass} onClick={watchAgain}>
                      Watch again
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          <div role="status" aria-live="polite" aria-atomic="true">
            {isAttempt && !isStreaming && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 bg-black/50">
                <span
                  className="size-12 animate-spin rounded-full border-4 border-foreground/20 border-t-emerald-300 sm:size-16"
                  aria-hidden="true"
                />
                <span className="text-sm font-medium text-foreground sm:text-base">Starting camera…</span>
              </div>
            )}

            {isStreaming && (
              <div className="absolute top-4 left-4 flex items-center gap-2 rounded-full bg-black/60 px-4 py-2 text-sm font-medium text-foreground">
                <span className="size-2.5 rounded-full bg-red-400 motion-safe:animate-pulse" aria-hidden="true" />
                Live analysis · <span className="tabular-nums">{secondsLeft} s</span>
              </div>
            )}

            {isStreaming && (handsMissing || wrongGloss) && (
              <div className="absolute inset-x-4 bottom-4 flex justify-center">
                <p
                  className={`m-0 rounded-2xl px-5 py-3 text-base font-semibold backdrop-blur-sm sm:text-lg ${
                    handsMissing ? 'bg-sky-950/80 text-info' : 'bg-amber-950/80 text-warning'
                  }`}
                >
                  {handsMissing ? (
                    "I can't see your hands. Are you there?"
                  ) : (
                    <>That looks more like <strong className="text-foreground">{wrongGloss}</strong></>
                  )}
                </p>
              </div>
            )}

            {isFeedback && (
              <div className="absolute inset-0 grid place-items-center bg-emerald-950/40">
                <div className="grid size-28 place-items-center rounded-full border-2 border-emerald-300/70 bg-emerald-500/25 text-positive shadow-[0_0_100px_rgba(52,211,153,0.4)] backdrop-blur-sm sm:size-40">
                  <svg
                    className="size-16 sm:size-24"
                    viewBox="0 0 48 48"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="m11 25 9 9 18-20" />
                  </svg>
                </div>
                <span className="sr-only">Correct sign!</span>
              </div>
            )}

            {/* Step 3b: no correct sign in time, or the camera or service failed */}
            {phase === 'stopped' && (
              <div className="absolute inset-0 z-20 grid place-items-center bg-black/70 p-4">
                <div className="flex max-w-sm flex-col items-center gap-3">
                  <h3 className="m-0 text-2xl font-bold text-foreground">
                    {stopReason === 'timeout'
                      ? "Time's up"
                      : stopReason === 'camera'
                        ? 'Camera not available'
                        : 'Recognition stopped'}
                  </h3>
                  <p className="m-0 text-sm text-soft">
                    {stopReason === 'timeout'
                      ? 'The sign was not recognized within 30 seconds.'
                      : stopReason === 'camera'
                        ? cameraProblemMessage[cameraIssue]
                        : 'Connection to the recognition service failed. You can try again.'}
                  </p>
                  <div className="mt-2 flex flex-wrap justify-center gap-3">
                    <button type="button" className={primaryButtonClass} onClick={beginAttempt}>
                      Try again
                    </button>
                    {canWatchExample && (
                      <button type="button" className={secondaryButtonClass} onClick={showExample}>
                        Watch the example
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Step 2: looping example in the corner to sign along */}
          {isAttempt && activeMedia && isMiniPlayerVisible && (
            <div className="absolute top-3 right-3 z-30 flex w-44 flex-col overflow-hidden rounded-2xl border border-emerald-400/40 bg-surface/95 shadow-2xl backdrop-blur-md transition-all sm:w-56">
              <div className="flex items-center justify-between border-b border-foreground/10 bg-foreground/5 px-2.5 py-1.5 text-xs">
                <span className="text-[0.7rem] font-semibold text-foreground">Example</span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setIsExpandedModal(true)}
                    className="cursor-pointer rounded p-1 text-muted hover:bg-foreground/10 hover:text-foreground"
                    title="Expand full size"
                  >
                    ⤢
                  </button>
                  <button
                    type="button"
                    onClick={() => setIsMiniPlayerVisible(false)}
                    className="cursor-pointer rounded p-1 text-subtle hover:bg-foreground/10 hover:text-danger"
                    title="Hide example"
                  >
                    ✕
                  </button>
                </div>
              </div>
              <div className="relative flex aspect-video w-full items-center justify-center overflow-hidden bg-black">
                {mediaLoadError ? renderMediaError(activeMedia.url) : renderMediaContent(activeMedia, 'mini')}
              </div>
              {renderMediaSwitcher(true)}
            </div>
          )}

          {isAttempt && activeMedia && !isMiniPlayerVisible && (
            <button
              type="button"
              onClick={() => setIsMiniPlayerVisible(true)}
              className="absolute top-3 right-3 z-30 cursor-pointer rounded-full bg-black/60 px-3 py-1.5 text-xs font-semibold text-foreground transition hover:bg-black/80"
            >
              🎥 Show example
            </button>
          )}
        </div>

        {phase === 'example' && renderMediaSwitcher(false)}


        {!isIntro && currentExercise.instructions && (
          <div className={`${panelClass} mx-auto mt-4 max-w-2xl p-4 text-left`}>
            <p className="m-0 text-xs font-semibold tracking-wide text-accent uppercase">How to perform the sign</p>
            <p className="mt-1.5 mb-0 text-sm leading-relaxed whitespace-pre-line text-foreground">
              {currentExercise.instructions}
            </p>
          </div>
        )}

        {phase === 'example' && (
          <button
            type="button"
            className={`${primaryButtonClass} mt-5 px-8 py-4 text-lg`}
            onClick={beginAttempt}
          >
            My turn
          </button>
        )}
      </div>

      {/* MODAL: Expanded example */}
      {isExpandedModal && activeMedia && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <div className={`${panelClass} flex w-full max-w-2xl flex-col overflow-hidden p-5`}>
            <div className="flex items-center justify-between border-b border-slate-400/15 pb-3">
              <h3 className="m-0 text-base font-bold text-foreground">Example</h3>
              <button
                type="button"
                onClick={() => setIsExpandedModal(false)}
                className="cursor-pointer rounded-lg p-1 text-subtle hover:bg-foreground/10 hover:text-foreground"
                title="Close"
              >
                ✕
              </button>
            </div>

            <div data-theme="dark" className="relative mt-4 flex aspect-video w-full items-center justify-center overflow-hidden rounded-xl border border-slate-700/60 bg-black">
              {renderMediaContent(activeMedia, 'full')}
            </div>

            <div className="mt-4 flex items-center justify-between">
              {renderMediaSwitcher(false) || <span />}
              <a
                href={activeMedia.url}
                target="_blank"
                rel="noreferrer"
                className="text-xs text-positive transition hover:underline"
              >
                Open in new tab ↗
              </a>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
