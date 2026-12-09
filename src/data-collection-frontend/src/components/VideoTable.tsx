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

function getVideosUrl(datasetId: number | null, pagination?: Pagination) {
  const filter = datasetId === null ? 'unassigned=true' : `dataset_id=${datasetId}`
  const page = pagination?.page ?? 0
  const limit = pagination?.pageSize ?? UNPAGED_LIMIT
  return `/api/v1/videos/?page=${page}&limit=${limit}&${filter}`
}

export default function VideoTable({
  datasetId,
  heading,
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
      columns={columns}
      url={getVideosUrl(datasetId, pagination)}
      getRowKey={(video) => video.id}
      refreshKey={(refreshKey ?? 0) + pollKey}
      onRowClick={onVideoClick}
      rowAriaLabel={(video) => `Select video ${video.name}`}
      selectedRowKey={selectedVideoId}
      onRowsChange={handleRowsChange}
      emptyDescription={emptyDescription}
      actions={actions}
      checkedRowKeys={checkedVideoIds}
      onCheckedRowKeysChange={onCheckedVideoIdsChange}
      pagination={pagination}
      onTotalChange={onTotalChange}
    />
  )
}
