import { useId, useState } from 'react'
import type { ChangeEvent, DragEvent, FormEvent } from 'react'
import { toast } from 'sonner'
import { apiErrorMessage, createImportDatasetJob, getUploadUrl, uploadFileWithProgress } from '../actions'
import {
  fieldControlClass,
  fieldLabelClass,
  panelClass,
  panelLabelClass,
  primaryButtonClass,
  secondaryButtonClass,
} from '../ui/classes'

// Must match MAX_ARCHIVE_BYTES in the backend (app/services/dataset_archive.py).
const MAX_ARCHIVE_BYTES = 1024 ** 3
const ZIP_TYPE = 'application/zip'

function isZipFile(file: File) {
  return file.name.toLowerCase().endsWith('.zip')
}

function archiveUploadKey(filename: string) {
  return `dataset-imports/${filename.replace(/[\\/\s]+/g, '-')}`
}

type ImportDatasetDialogProps = {
  onCancel: () => void
  // The import job is queued; the worker creates the dataset.
  onImported: () => void
}

// Uploads a zip with one folder per gesture class (videos inside) and queues its import as a new
// dataset: missing gesture classes are created, every video gets a clip of its whole length.
export default function ImportDatasetDialog({ onCancel, onImported }: ImportDatasetDialogProps) {
  const inputId = useId()
  const [isDragging, setIsDragging] = useState(false)
  const [archive, setArchive] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  // Share of the archive sent; null when not uploading.
  const [progress, setProgress] = useState<number | null>(null)

  const isSubmitting = progress !== null
  const isSubmitDisabled = isSubmitting || !archive || !name.trim()

  const assignArchive = (file: File | null) => {
    if (!file) {
      return
    }
    if (!isZipFile(file)) {
      toast.error('Only .zip archives can be imported')
      return
    }
    if (file.size > MAX_ARCHIVE_BYTES) {
      toast.error('The archive is larger than 1 GB')
      return
    }
    setArchive(file)
    setName(file.name.replace(/\.zip$/i, ''))
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!archive || isSubmitDisabled) {
      return
    }

    setProgress(0)
    try {
      const target = await getUploadUrl({
        s3_key: archiveUploadKey(archive.name),
        content_type: ZIP_TYPE,
      })
      await uploadFileWithProgress(target.url, archive, ZIP_TYPE, setProgress)
      await createImportDatasetJob({
        archive_filepath: target.key,
        archive_name: archive.name,
        dataset_name: name.trim(),
        dataset_description: description.trim(),
      })
      onImported()
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to upload and import the dataset'))
      setProgress(null)
    }
  }

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    assignArchive(event.target.files?.[0] ?? null)
    event.target.value = ''
  }

  const handleDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault()
    setIsDragging(false)
    assignArchive(event.dataTransfer.files?.[0] ?? null)
  }

  return (
    <div
      className="fixed inset-0 z-20 grid place-items-center bg-[#03060c]/70 p-6 backdrop-blur-xl max-[560px]:items-end max-[560px]:p-3.5"
      role="presentation"
    >
      <section
        className={`${panelClass} w-full max-w-[560px]`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="import-dataset-dialog-title"
      >
        <header className="border-b border-slate-400/10 px-[22px] py-5">
          <p className={panelLabelClass}>Dataset import</p>
          <h2
            className="mt-2 mb-0 text-[1.35rem] font-semibold tracking-normal text-[#f5f7fb]"
            id="import-dataset-dialog-title"
          >
            Import Dataset
          </h2>
          <p className="mt-2 mb-0 text-sm text-[#738099]">
            A .zip (at most 1 GB) with one folder per gesture class and its videos inside, e.g.{' '}
            <code className="text-[#a8b0c3]">dom/nagranie1.mp4</code>. Missing gesture classes are
            created; every video gets a clip of its whole length (type Dynamic).
          </p>
        </header>

        <form className="grid gap-[18px] p-[22px]" onSubmit={handleSubmit}>
          <div className="grid gap-2">
            <label className={fieldLabelClass} htmlFor={inputId}>
              Archive
            </label>
            <label
              className={[
                'grid min-h-36 cursor-pointer place-items-center rounded-[18px] border border-dashed p-6 text-center transition duration-150',
                'bg-[linear-gradient(135deg,rgba(61,217,179,0.08),transparent_36%),linear-gradient(225deg,rgba(75,123,255,0.1),transparent_30%),rgba(7,11,18,0.86)]',
                isDragging
                  ? '-translate-y-px border-emerald-300/45 bg-[#0a1018]/95'
                  : 'border-slate-400/20 hover:-translate-y-px hover:border-emerald-300/45 hover:bg-[#0a1018]/95',
              ].join(' ')}
              htmlFor={inputId}
              onDragEnter={(event) => {
                event.preventDefault()
                setIsDragging(true)
              }}
              onDragOver={(event) => {
                event.preventDefault()
                setIsDragging(true)
              }}
              onDragLeave={(event) => {
                event.preventDefault()
                if (event.currentTarget === event.target) {
                  setIsDragging(false)
                }
              }}
              onDrop={handleDrop}
            >
              <input
                id={inputId}
                className="sr-only"
                type="file"
                accept=".zip,application/zip"
                onChange={handleFileChange}
                disabled={isSubmitting}
              />
              <div className="grid gap-2">
                <h3 className="m-0 text-[1.2rem] font-semibold tracking-normal text-[#f5f7fb]">
                  {archive ? archive.name : 'Drop .zip here'}
                </h3>
                <p className="m-0 text-sm text-[#a8b0c3]">
                  {archive
                    ? `${(archive.size / 1024 ** 2).toFixed(1)} MB · click to replace`
                    : 'Drag and drop the archive here, or click to browse.'}
                </p>
              </div>
            </label>
          </div>

          {archive ? (
            <>
              <div className="grid gap-2">
                <label className={fieldLabelClass} htmlFor="import-dataset-name">
                  Dataset name
                </label>
                <input
                  id="import-dataset-name"
                  className={fieldControlClass}
                  type="text"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  disabled={isSubmitting}
                  autoFocus
                />
                <p className="m-0 text-xs text-[#738099]">Must differ from every other dataset name.</p>
              </div>

              <div className="grid gap-2">
                <label className={fieldLabelClass} htmlFor="import-dataset-description">
                  Description
                </label>
                <textarea
                  id="import-dataset-description"
                  className={`${fieldControlClass} min-h-[96px] resize-y`}
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  disabled={isSubmitting}
                />
              </div>
            </>
          ) : null}

          {progress !== null ? (
            <div className="grid gap-1.5" aria-live="polite">
              <div className="h-1.5 overflow-hidden rounded-full bg-slate-400/15">
                <div
                  className="h-full rounded-full bg-emerald-300 transition-[width]"
                  style={{ width: `${Math.round(progress * 100)}%` }}
                />
              </div>
              <p className="m-0 text-xs text-[#a8b0c3] [font-variant-numeric:tabular-nums]">
                Uploading… {Math.round(progress * 100)}%
              </p>
            </div>
          ) : null}

          <div className="flex justify-end gap-2.5 max-[560px]:grid">
            <button
              className={secondaryButtonClass}
              type="button"
              onClick={onCancel}
              disabled={isSubmitting}
            >
              Cancel
            </button>
            <button className={primaryButtonClass} type="submit" disabled={isSubmitDisabled}>
              {isSubmitting ? 'Uploading' : 'Start Import'}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
