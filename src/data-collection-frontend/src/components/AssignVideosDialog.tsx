import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { toast } from 'sonner'
import { getDatasets } from '../actions'
import type { Dataset } from '../actions'
import {
  fieldControlClass,
  fieldLabelClass,
  panelClass,
  panelLabelClass,
  primaryButtonClass,
  secondaryButtonClass,
} from '../ui/classes'

type AssignVideosDialogProps = {
  videoCount: number
  isSubmitting: boolean
  onCancel: () => void
  onSubmit: (dataset: Dataset) => Promise<void>
}

export default function AssignVideosDialog({
  videoCount,
  isSubmitting,
  onCancel,
  onSubmit,
}: AssignVideosDialogProps) {
  const [datasets, setDatasets] = useState<Dataset[] | null>(null)
  const [datasetId, setDatasetId] = useState('')
  const selectedDataset = datasets?.find((dataset) => String(dataset.id) === datasetId)

  useEffect(() => {
    let isCancelled = false

    getDatasets()
      .then((result) => {
        if (!isCancelled) {
          setDatasets(result)
        }
      })
      .catch(() => {
        if (!isCancelled) {
          setDatasets([])
          toast.error('Unable to load datasets')
        }
      })

    return () => {
      isCancelled = true
    }
  }, [])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (selectedDataset && !isSubmitting) {
      await onSubmit(selectedDataset)
    }
  }

  return (
    <div
      className="fixed inset-0 z-20 grid place-items-center bg-[#03060c]/70 p-6 backdrop-blur-xl max-[560px]:items-end max-[560px]:p-3.5"
      role="presentation"
    >
      <section
        className={`${panelClass} w-full max-w-[460px]`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="assign-videos-dialog-title"
      >
        <header className="border-b border-slate-400/10 px-[22px] py-5">
          <p className={panelLabelClass}>Unassigned videos</p>
          <h2
            className="mt-2 mb-0 text-[1.35rem] font-semibold tracking-normal text-[#f5f7fb]"
            id="assign-videos-dialog-title"
          >
            Add {videoCount} {videoCount === 1 ? 'video' : 'videos'} to dataset
          </h2>
        </header>

        <form className="grid gap-[18px] p-[22px]" onSubmit={handleSubmit}>
          <label className="grid gap-2">
            <span className={fieldLabelClass}>Dataset</span>
            <select
              className={fieldControlClass}
              value={datasetId}
              onChange={(event) => setDatasetId(event.target.value)}
              disabled={isSubmitting || !datasets?.length}
              autoFocus
            >
              <option value="">
                {datasets === null
                  ? 'Loading datasets...'
                  : datasets.length === 0
                    ? 'No datasets'
                    : 'Select dataset'}
              </option>
              {datasets?.map((dataset) => (
                <option key={dataset.id} value={dataset.id}>
                  {dataset.name}
                </option>
              ))}
            </select>
          </label>

          <div className="flex justify-end gap-2.5 max-[560px]:grid">
            <button
              className={secondaryButtonClass}
              type="button"
              onClick={onCancel}
              disabled={isSubmitting}
            >
              cancel
            </button>
            <button
              className={primaryButtonClass}
              type="submit"
              disabled={isSubmitting || !selectedDataset}
            >
              {isSubmitting ? 'adding' : 'add'}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
