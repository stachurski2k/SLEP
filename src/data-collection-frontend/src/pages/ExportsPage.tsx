import { useCallback, useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { deleteExportDatasetJob, getExportDownloadUrl } from '../actions'
import type { ExportDatasetJob, ExportFormat } from '../actions'
import ConfirmDeleteDialog from '../components/ConfirmDeleteDialog'
import CustomTable from '../components/CustomTable'
import type {
  CustomTableAction,
  CustomTableColumn,
} from '../components/CustomTable'
import DownloadIcon from '../components/icons/DownloadIcon'
import JobStatusBadge from '../components/JobStatusBadge'
import TrashIcon from '../components/icons/TrashIcon'
import { useAuth } from '../auth'
import { authorColumn } from '../components/authorColumn'
import { sizeColumn } from '../components/sizeColumn'
import { panelClass } from '../ui/classes'

const POLL_INTERVAL_MS = 3000

const formatLabels: Record<ExportFormat, string> = {
  sequences: 'Sequences',
  raw: 'Raw (former)',
  training: 'Training (former)',
}

function isPending(job: ExportDatasetJob) {
  return job.status === 'in_queue' || job.status === 'processing'
}

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

export default function ExportsPage() {
  // Only administrators delete exports.
  const { isAdmin } = useAuth()
  const [tableRefreshKey, setTableRefreshKey] = useState(0)
  const [hasPendingJobs, setHasPendingJobs] = useState(false)
  const [jobPendingDelete, setJobPendingDelete] =
    useState<ExportDatasetJob | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)

  const handleRowsChange = useCallback((jobs: ExportDatasetJob[]) => {
    setHasPendingJobs(jobs.some(isPending))
  }, [])

  // Refresh statuses only while some export is still running.
  useEffect(() => {
    if (!hasPendingJobs) {
      return
    }

    const timeoutId = window.setTimeout(
      () => setTableRefreshKey((currentKey) => currentKey + 1),
      POLL_INTERVAL_MS,
    )

    return () => window.clearTimeout(timeoutId)
  }, [hasPendingJobs, tableRefreshKey])

  const columns = useMemo<CustomTableColumn<ExportDatasetJob>[]>(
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
        className: 'font-semibold text-[#f5f7fb]',
        render: (job) => job.dataset_name,
      },
      {
        id: 'status',
        header: 'Status',
        render: (job) => <JobStatusBadge status={job.status} />,
      },
      {
        id: 'format',
        header: 'Format',
        className: 'text-[#a8b0c3]',
        render: (job) => formatLabels[job.format],
      },
      sizeColumn<ExportDatasetJob>(
        (job) => job.size_bytes,
        'Unknown: the export is not finished or was made before sizes were stored.',
      ),
      authorColumn<ExportDatasetJob>('Exported by', (job) => job.created_by),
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

  const actions = useMemo<CustomTableAction<ExportDatasetJob>[]>(
    () => ([
      {
        id: 'download',
        label: 'Download export',
        ariaLabel: (job) => `Download export ${job.id} of ${job.dataset_name}`,
        isDisabled: (job) => job.status !== 'done',
        onClick: async (job) => {
          try {
            const { url } = await getExportDownloadUrl(job.id)
            // The URL is served as an attachment, so the page stays where it is.
            window.location.assign(url)
          } catch {
            toast.error('Unable to download export')
          }
        },
        icon: <DownloadIcon />,
      },
      {
        id: 'delete',
        label: 'Delete export',
        ariaLabel: (job) => `Delete export ${job.id} of ${job.dataset_name}`,
        isDisabled: (job) => job.status === 'processing',
        onClick: (job) => setJobPendingDelete(job),
        icon: <TrashIcon />,
        className:
          'hover:border-rose-400/40 hover:bg-rose-400/10 hover:text-rose-200 focus-visible:outline-rose-300',
      },
    ] satisfies CustomTableAction<ExportDatasetJob>[]).filter(
      (action) => isAdmin || action.id !== 'delete',
    ),
    [isAdmin],
  )

  const handleDeleteJob = async () => {
    if (!jobPendingDelete) {
      return
    }

    setIsDeleting(true)

    try {
      await deleteExportDatasetJob(jobPendingDelete.id)
      setJobPendingDelete(null)
      setTableRefreshKey((currentKey) => currentKey + 1)
    } catch {
      toast.error('Unable to delete export')
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <>
      <section className={panelClass}>
        <CustomTable<ExportDatasetJob>
          label="exports"
          columns={columns}
          actions={actions}
          url="/api/v1/export-dataset-jobs/"
          getRowKey={(job) => job.id}
          onRowsChange={handleRowsChange}
          refreshKey={tableRefreshKey}
          emptyDescription="Export a dataset from its page to see it here."
        />
      </section>

      {jobPendingDelete ? (
        <ConfirmDeleteDialog
          sectionLabel="Deleting Export"
          description={
            <p className="m-0">
              Delete export {jobPendingDelete.id} of{' '}
              <span className="font-semibold text-[#f5f7fb]">
                {jobPendingDelete.dataset_name}
              </span>
              ? The exported file will be removed as well.
            </p>
          }
          isDeleting={isDeleting}
          onCancel={() => {
            if (!isDeleting) {
              setJobPendingDelete(null)
            }
          }}
          onDelete={handleDeleteJob}
        />
      ) : null}
    </>
  )
}
