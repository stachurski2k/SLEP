import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ImportVideoJob } from '../actions'
import CustomTable from './CustomTable'
import type { CustomTableColumn } from './CustomTable'
import JobStatusBadge from './JobStatusBadge'

const POLL_INTERVAL_MS = 3000
const IMPORT_JOBS_LIMIT = 50

const truncatedTextClass = 'block overflow-hidden text-ellipsis whitespace-nowrap'

type ImportJobsTableProps = {
  datasetId: number
  refreshKey?: number
  // Called when an import shown as queued or processing has finished (e.g. to reload the videos).
  onImportFinished?: () => void
}

function isPending(job: ImportVideoJob) {
  return job.status === 'in_queue' || job.status === 'processing'
}

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

// Unfinished imports into one dataset (queued, processing or failed), newest first. Refreshes
// itself while some import is still running; a finished import drops out of the list.
export default function ImportJobsTable({
  datasetId,
  refreshKey = 0,
  onImportFinished,
}: ImportJobsTableProps) {
  const [pollKey, setPollKey] = useState(0)
  const [hasPendingJobs, setHasPendingJobs] = useState(false)
  const pendingJobIds = useRef<Set<number> | null>(null)
  const onImportFinishedRef = useRef(onImportFinished)

  useEffect(() => {
    onImportFinishedRef.current = onImportFinished
  }, [onImportFinished])

  const handleRowsChange = useCallback((jobs: ImportVideoJob[]) => {
    const nextPendingIds = new Set(jobs.filter(isPending).map((job) => job.id))
    const previousPendingIds = pendingJobIds.current
    pendingJobIds.current = nextPendingIds
    setHasPendingJobs(nextPendingIds.size > 0)

    if (
      previousPendingIds &&
      [...previousPendingIds].some((jobId) => !nextPendingIds.has(jobId))
    ) {
      onImportFinishedRef.current?.()
    }
  }, [])

  useEffect(() => {
    if (!hasPendingJobs) {
      return
    }

    const timeoutId = window.setTimeout(
      () => setPollKey((currentKey) => currentKey + 1),
      POLL_INTERVAL_MS,
    )

    return () => window.clearTimeout(timeoutId)
  }, [hasPendingJobs, pollKey])

  const columns = useMemo<CustomTableColumn<ImportVideoJob>[]>(
    () => [
      {
        id: 'id',
        header: 'ID',
        className: 'w-24 text-[#738099] [font-variant-numeric:tabular-nums]',
        render: (job) => job.id,
      },
      {
        id: 'name',
        header: 'Video',
        className: 'w-[260px] font-semibold text-[#f5f7fb]',
        render: (job) => <span className={truncatedTextClass}>{job.video_name}</span>,
      },
      {
        id: 'status',
        header: 'Status',
        className: 'w-36',
        render: (job) => (
          <JobStatusBadge status={job.status} title={job.error_message ?? undefined} />
        ),
      },
      {
        id: 'message',
        header: 'Message',
        className: 'max-w-[360px] text-[#a8b0c3]',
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
      {
        id: 'updated',
        header: 'Updated',
        className: 'text-[#a8b0c3] [font-variant-numeric:tabular-nums]',
        render: (job) => formatDate(job.updated_at),
      },
    ],
    [],
  )

  return (
    <CustomTable<ImportVideoJob>
      label="imports"
      heading="Unfinished Imports"
      columns={columns}
      url={`/api/v1/import-video-jobs/?page=0&limit=${IMPORT_JOBS_LIMIT}&dataset_id=${datasetId}&unfinished=true`}
      getRowKey={(job) => job.id}
      refreshKey={refreshKey + pollKey}
      onRowsChange={handleRowsChange}
      emptyDescription="Every import into this dataset has finished."
    />
  )
}
