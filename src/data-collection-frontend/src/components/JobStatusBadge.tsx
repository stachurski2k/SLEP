// Status of a background job (import or export), as the API reports it.
export type JobStatus = 'in_queue' | 'processing' | 'done' | 'error'

const statusLabels: Record<JobStatus, string> = {
  in_queue: 'In queue',
  processing: 'Processing',
  done: 'Done',
  error: 'Error',
}

const statusClasses: Record<JobStatus, string> = {
  in_queue: 'border-slate-400/20 bg-slate-400/10 text-[#a8b0c3]',
  processing: 'border-sky-300/30 bg-sky-300/10 text-sky-200',
  done: 'border-emerald-300/30 bg-emerald-300/10 text-emerald-200',
  error: 'border-rose-400/30 bg-rose-400/10 text-rose-200',
}

type JobStatusBadgeProps = {
  status: JobStatus
  title?: string
}

export default function JobStatusBadge({ status, title }: JobStatusBadgeProps) {
  return (
    <span
      className={`inline-flex rounded-full border px-2 text-xs leading-[18px] whitespace-nowrap ${statusClasses[status]}`}
      title={title}
    >
      {statusLabels[status]}
    </span>
  )
}
