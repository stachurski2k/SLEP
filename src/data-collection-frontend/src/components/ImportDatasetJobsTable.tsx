import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ImportDatasetJob } from '../actions'
import CustomTable from './CustomTable'
import type { CustomTableColumn } from './CustomTable'
import JobStatusBadge from './JobStatusBadge'

const POLL_INTERVAL_MS = 3000
const IMPORT_JOBS_LIMIT = 50

const truncatedTextClass = 'block overflow-hidden text-ellipsis whitespace-nowrap'

type ImportDatasetJobsTableProps = {
  refreshKey?: number
  // Called when an archive has been unpacked (its dataset now exists) or all its videos have
  // been imported, e.g. to reload the dataset list.
  onDatasetsChanged?: () => void
  onOpenDataset: (datasetId: number) => void
}

function isUnpacking(job: ImportDatasetJob) {
  return job.status === 'in_queue' || job.status === 'processing'
}

function isRunningJob(job: ImportDatasetJob) {
  return isUnpacking(job) || job.videos_pending > 0
}

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

function videoProgress(job: ImportDatasetJob) {
  if (job.video_count === null) {
    return null
  }
  const failed = job.videos_failed > 0 ? ` · ${job.videos_failed} failed` : ''
  return `${job.videos_done}/${job.video_count} done${failed}`
}

// Dataset imports not finished yet: still unpacking, failed, or with videos still being imported
// (newest first). Refreshes itself while some are running; the details of each video's import
// are on the dataset's page.
export default function ImportDatasetJobsTable({
  refreshKey = 0,
  onDatasetsChanged,
  onOpenDataset,
}: ImportDatasetJobsTableProps) {
  const [pollKey, setPollKey] = useState(0)
  const [isRunning, setIsRunning] = useState(false)
  const trackedJobIds = useRef<{ unpacking: Set<number>; running: Set<number> } | null>(null)
  const onDatasetsChangedRef = useRef(onDatasetsChanged)

  useEffect(() => {
    onDatasetsChangedRef.current = onDatasetsChanged
  }, [onDatasetsChanged])

  const handleRowsChange = useCallback((jobs: ImportDatasetJob[]) => {
    // Unpacked jobs (their dataset appears) and jobs whose videos all finished (sizes change).
    const nextIds = {
      unpacking: new Set(jobs.filter(isUnpacking).map((job) => job.id)),
      running: new Set(jobs.filter(isRunningJob).map((job) => job.id)),
    }
    const previousIds = trackedJobIds.current
    trackedJobIds.current = nextIds
    setIsRunning(nextIds.running.size > 0)

    const lostAny = (previous: Set<number>, next: Set<number>) =>
      [...previous].some((jobId) => !next.has(jobId))
    if (
      previousIds &&
      (lostAny(previousIds.unpacking, nextIds.unpacking) ||
        lostAny(previousIds.running, nextIds.running))
    ) {
      onDatasetsChangedRef.current?.()
    }
  }, [])

  useEffect(() => {
    if (!isRunning) {
      return
    }

    const timeoutId = window.setTimeout(
      () => setPollKey((currentKey) => currentKey + 1),
      POLL_INTERVAL_MS,
    )

    return () => window.clearTimeout(timeoutId)
  }, [isRunning, pollKey])

  const columns = useMemo<CustomTableColumn<ImportDatasetJob>[]>(
    () => [
      {
        id: 'id',
        header: 'ID',
        className: 'w-24 text-[#738099] [font-variant-numeric:tabular-nums]',
        render: (job) => job.id,
      },
      {
        id: 'dataset',
        header: 'Dataset',
        className: 'w-[220px] font-semibold text-[#f5f7fb]',
        render: (job) =>
          job.dataset_id !== null ? (
            <button
              type="button"
              className={`${truncatedTextClass} max-w-full cursor-pointer text-left underline decoration-slate-400/40 underline-offset-4 hover:text-emerald-200`}
              onClick={() => onOpenDataset(job.dataset_id as number)}
            >
              {job.dataset_name}
            </button>
          ) : (
            <span className={truncatedTextClass}>{job.dataset_name}</span>
          ),
      },
      {
        id: 'archive',
        header: 'Archive',
        className: 'w-[200px] text-[#a8b0c3]',
        render: (job) => (
          <span className={truncatedTextClass} title={job.archive_name}>
            {job.archive_name}
          </span>
        ),
      },
      {
        id: 'status',
        header: 'Unpacking',
        className: 'w-32',
        render: (job) => (
          <JobStatusBadge status={job.status} title={job.error_message ?? undefined} />
        ),
      },
      {
        id: 'videos',
        header: 'Videos',
        className: 'w-44 text-[#a8b0c3] [font-variant-numeric:tabular-nums]',
        render: (job) => {
          const progress = videoProgress(job)
          return progress ? (
            <span title={job.created_class_count ? `${job.created_class_count} new gesture classes` : undefined}>
              {progress}
            </span>
          ) : null
        },
      },
      {
        id: 'message',
        header: 'Message',
        className: 'max-w-[320px] text-[#a8b0c3]',
        render: (job) =>
          job.error_message ? (
            <span className={truncatedTextClass} title={job.error_message}>
              {job.error_message}
            </span>
          ) : null,
      },
      {
        id: 'created',
        header: 'Created',
        className: 'text-[#a8b0c3] [font-variant-numeric:tabular-nums]',
        render: (job) => formatDate(job.created_at),
      },
    ],
    [onOpenDataset],
  )

  return (
    <CustomTable<ImportDatasetJob>
      label="dataset imports"
      heading="Unfinished Dataset Imports"
      columns={columns}
      url={`/api/v1/import-dataset-jobs/?page=0&limit=${IMPORT_JOBS_LIMIT}&unfinished=true`}
      getRowKey={(job) => job.id}
      refreshKey={refreshKey + pollKey}
      onRowsChange={handleRowsChange}
      emptyDescription="Every dataset import has finished."
    />
  )
}
