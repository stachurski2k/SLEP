import { useCallback, useEffect, useMemo, useState } from 'react'
import type { Key } from 'react'
import { isLandmarkJobActive } from '../actions'
import type { LandmarkJobStatus, Video } from '../actions'
import { authorColumn } from './authorColumn'
import { formatBytes, sizeColumn } from './sizeColumn'
import CustomTable from './CustomTable'
import type { CustomTableAction, CustomTableColumn } from './CustomTable'
import type { Pagination } from './usePagination'

// Without pagination the table shows the first videos only.
const UNPAGED_LIMIT = 50

const POLL_INTERVAL_MS = 3000

// Typing waits this long before the list is requested again.
const FILTER_DELAY_MS = 300

type VideoFilters = {
  name: string
  gestureClass: string
  author: string
  onlyUnlabeled: boolean
}

const NO_FILTERS: VideoFilters = { name: '', gestureClass: '', author: '', onlyUnlabeled: false }

const filterInputClass =
  'min-w-0 rounded-[12px] border border-slate-400/15 bg-[#070b12]/80 px-3 py-2 text-sm text-[#f5f7fb] outline-none transition placeholder:text-[#738099] focus:border-emerald-300/40 disabled:opacity-40'

// Video and landmarks together; unknown while the video itself is not measured.
function videoSize(video: Video) {
  return video.size_bytes == null ? null : video.size_bytes + (video.landmarks_size_bytes ?? 0)
}

function formatOptionalBytes(bytes: number | null | undefined) {
  return bytes == null ? 'not measured' : formatBytes(bytes)
}

const truncatedTextClass = 'overflow-hidden text-ellipsis whitespace-nowrap'

// A finished recomputation needs no badge: the landmarks are simply current.
const landmarkStatusLabels: Record<Exclude<LandmarkJobStatus, 'done'>, string> = {
  in_queue: 'Queued',
  processing: 'Recomputing',
  error: 'Failed',
}

const landmarkStatusClasses: Record<Exclude<LandmarkJobStatus, 'done'>, string> = {
  in_queue: 'border-slate-400/20 bg-slate-400/10 text-[#a8b0c3]',
  processing: 'border-sky-300/30 bg-sky-300/10 text-sky-200',
  error: 'border-rose-400/30 bg-rose-400/10 text-rose-200',
}

function LandmarkStatusBadge({ video }: { video: Video }) {
  const job = video.landmarks_job
  if (!job || job.status === 'done') {
    return null
  }

  return (
    <span
      className={`inline-flex rounded-full border px-2 text-xs leading-[18px] whitespace-nowrap ${landmarkStatusClasses[job.status]}`}
      title={job.error_message ?? undefined}
    >
      {landmarkStatusLabels[job.status]}
    </span>
  )
}

type VideoTableProps = {
  // null lists the videos without a dataset
  datasetId: number | null
  heading: string
  // false hides the heading and the count (the dataset page shows them in its statistics).
  showHeader?: boolean
  refreshKey?: number
  selectedVideoId?: Key | null
  onVideoClick?: (video: Video) => void
  onRowsChange?: (videos: Video[]) => void
  emptyDescription?: string
  actions?: CustomTableAction<Video>[]
  checkedVideoIds?: Key[]
  onCheckedVideoIdsChange?: (videoIds: Key[]) => void
  pagination?: Pagination
  onTotalChange?: (total: number) => void
}

function getVideosUrl(datasetId: number | null, filters: VideoFilters, pagination?: Pagination) {
  const params = new URLSearchParams({
    page: String(pagination?.page ?? 0),
    limit: String(pagination?.pageSize ?? UNPAGED_LIMIT),
  })
  if (datasetId === null) {
    params.set('unassigned', 'true')
  } else {
    params.set('dataset_id', String(datasetId))
  }
  const name = filters.name.trim()
  if (name) {
    params.set('name', name)
  }
  const author = filters.author.trim()
  if (author) {
    params.set('author', author)
  }
  if (filters.onlyUnlabeled) {
    params.set('unlabeled', 'true')
  } else if (filters.gestureClass.trim()) {
    params.set('gesture_class', filters.gestureClass.trim())
  }
  return `/api/v1/videos/?${params}`
}

function hasFilters(filters: VideoFilters) {
  return Boolean(
    filters.name.trim() || filters.gestureClass.trim() || filters.author.trim() || filters.onlyUnlabeled,
  )
}

export default function VideoTable({
  datasetId,
  heading,
  showHeader = true,
  refreshKey,
  selectedVideoId = null,
  onVideoClick,
  onRowsChange,
  emptyDescription = 'This dataset has no videos yet.',
  actions,
  checkedVideoIds,
  onCheckedVideoIdsChange,
  pagination,
  onTotalChange,
}: VideoTableProps) {
  const [pollKey, setPollKey] = useState(0)
  const [hasActiveJobs, setHasActiveJobs] = useState(false)
  // What the user typed, and what the list was last requested with (after FILTER_DELAY_MS).
  const [filters, setFilters] = useState<VideoFilters>(NO_FILTERS)
  const [appliedFilters, setAppliedFilters] = useState<VideoFilters>(NO_FILTERS)
  const onPageChange = pagination?.onPageChange

  useEffect(() => {
    if (filters === appliedFilters) {
      return
    }
    const timeoutId = window.setTimeout(() => {
      setAppliedFilters(filters)
      // Other filters, other pages: start from the first one.
      onPageChange?.(0)
    }, FILTER_DELAY_MS)
    return () => window.clearTimeout(timeoutId)
  }, [appliedFilters, filters, onPageChange])

  const updateFilters = (change: Partial<VideoFilters>) =>
    setFilters((current) => ({ ...current, ...change }))

  const handleRowsChange = useCallback(
    (videos: Video[]) => {
      setHasActiveJobs(videos.some((video) => isLandmarkJobActive(video.landmarks_job)))
      onRowsChange?.(videos)
    },
    [onRowsChange],
  )

  // Refresh only while some landmarks are queued or being recomputed.
  useEffect(() => {
    if (!hasActiveJobs) {
      return
    }

    const timeoutId = window.setTimeout(
      () => setPollKey((currentKey) => currentKey + 1),
      POLL_INTERVAL_MS,
    )

    return () => window.clearTimeout(timeoutId)
  }, [hasActiveJobs, pollKey])

  const columns = useMemo<CustomTableColumn<Video>[]>(
    () => [
      {
        id: 'id',
        header: 'ID',
        className:
          'w-24 text-[#738099] [font-variant-numeric:tabular-nums]',
        render: (video) => video.id,
      },
      {
        id: 'name',
        header: 'Name',
        className: 'max-w-[260px] font-semibold text-[#f5f7fb]',
        render: (video) => (
          <span className={`block ${truncatedTextClass}`} title={video.name}>
            {video.name}
          </span>
        ),
      },
      sizeColumn<Video>(
        videoSize,
        'Not measured yet. Recompute the landmarks to measure it.',
        (video) =>
          `Video ${formatOptionalBytes(video.size_bytes)}, landmarks ${formatOptionalBytes(video.landmarks_size_bytes)}`,
      ),
      {
        id: 'clips',
        header: 'Clips',
        className: 'w-20 [font-variant-numeric:tabular-nums]',
        render: (video) =>
          video.clips_count ? (
            <span className="text-[#f5f7fb]">{video.clips_count}</span>
          ) : (
            <span className="text-[#738099]" title="Not labeled yet">
              —
            </span>
          ),
      },
      {
        id: 'landmarks',
        header: 'Landmarks',
        className: 'w-36',
        render: (video) => <LandmarkStatusBadge video={video} />,
      },
      authorColumn<Video>('Added by', (video) => video.created_by),
    ],
    [],
  )

  return (
    <CustomTable<Video>
      label="videos"
      heading={heading}
      showHeader={showHeader}
      columns={columns}
      url={getVideosUrl(datasetId, appliedFilters, pagination)}
      getRowKey={(video) => video.id}
      refreshKey={(refreshKey ?? 0) + pollKey}
      onRowClick={onVideoClick}
      rowAriaLabel={(video) => `Select video ${video.name}`}
      selectedRowKey={selectedVideoId}
      onRowsChange={handleRowsChange}
      emptyDescription={
        hasFilters(appliedFilters) ? 'No videos match the filters.' : emptyDescription
      }
      toolbar={
        <div className="flex flex-wrap items-center gap-2.5 border-b border-slate-400/10 px-[22px] py-[10.8px]">
          <input
            className={`${filterInputClass} w-56`}
            type="search"
            placeholder="Name"
            aria-label="Filter videos by name"
            value={filters.name}
            onChange={(event) => updateFilters({ name: event.target.value })}
          />
          <input
            className={`${filterInputClass} w-56`}
            type="search"
            placeholder="Class"
            aria-label="Filter videos by the class of their clips"
            value={filters.gestureClass}
            disabled={filters.onlyUnlabeled}
            title={filters.onlyUnlabeled ? 'Unlabeled videos have no class' : undefined}
            onChange={(event) => updateFilters({ gestureClass: event.target.value })}
          />
          <input
            className={`${filterInputClass} w-56`}
            type="search"
            placeholder="Added by"
            aria-label="Filter videos by the e-mail of who added them"
            value={filters.author}
            onChange={(event) => updateFilters({ author: event.target.value })}
          />
          <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-[#a8b0c3]">
            <input
              type="checkbox"
              className="h-4 w-4 cursor-pointer accent-emerald-400"
              checked={filters.onlyUnlabeled}
              onChange={(event) => updateFilters({ onlyUnlabeled: event.target.checked })}
            />
            Only unlabeled
          </label>
        </div>
      }
      actions={actions}
      checkedRowKeys={checkedVideoIds}
      onCheckedRowKeysChange={onCheckedVideoIdsChange}
      pagination={pagination}
      onTotalChange={onTotalChange}
    />
  )
}
