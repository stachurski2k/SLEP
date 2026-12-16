import { useCallback, useMemo, useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { apiErrorMessage, createDataset, deleteDataset } from '../actions'
import type { Dataset, DatasetPayload } from '../actions'
import ConfirmDeleteDialog from '../components/ConfirmDeleteDialog'
import type { CustomTableAction } from '../components/CustomTable'
import DatasetTable from '../components/DatasetTable'
import DatasetEditorDialog from '../components/DatasetEditorDialog'
import ImportDatasetDialog from '../components/ImportDatasetDialog'
import ImportDatasetJobsTable from '../components/ImportDatasetJobsTable'
import TrashIcon from '../components/icons/TrashIcon'
import { getDatasetVideosPath } from '../routes'
import type { DatasetRouteState } from '../routes'
import { useAuth } from '../auth'
import { panelClass, primaryButtonClass, secondaryButtonClass, summaryPillClass } from '../ui/classes'

export default function DatasetsPage() {
  const navigate = useNavigate()
  // Only administrators delete datasets.
  const { isAdmin } = useAuth()
  const [tableRefreshKey, setTableRefreshKey] = useState(0)
  const [isDialogOpen, setIsDialogOpen] = useState(false)
  const [isImportDialogOpen, setIsImportDialogOpen] = useState(false)
  const [importsRefreshKey, setImportsRefreshKey] = useState(0)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [datasetPendingDelete, setDatasetPendingDelete] = useState<Dataset | null>(
    null,
  )
  const [isDeleting, setIsDeleting] = useState(false)
  const [deleteVideos, setDeleteVideos] = useState(false)

  const handleOpenDataset = (dataset: Dataset) => {
    navigate(getDatasetVideosPath(dataset.id), {
      state: { dataset } satisfies DatasetRouteState,
    })
  }

  const handleOpenDatasetById = useCallback(
    (datasetId: number) => navigate(getDatasetVideosPath(datasetId)),
    [navigate],
  )

  const refreshDatasets = useCallback(
    () => setTableRefreshKey((currentKey) => currentKey + 1),
    [],
  )

  const actions = useMemo<CustomTableAction<Dataset>[]>(
    () => [
      {
        id: 'delete',
        label: 'Delete dataset',
        ariaLabel: (dataset) => `Delete dataset ${dataset.name}`,
        onClick: (dataset) => {
          setDeleteVideos(false)
          setDatasetPendingDelete(dataset)
        },
        icon: <TrashIcon />,
        className:
          'hover:border-rose-400/40 hover:bg-rose-400/10 hover:text-rose-200 focus-visible:outline-rose-300',
      },
    ],
    [],
  )

  const handleCreateDataset = async (payload: DatasetPayload) => {
    setIsSubmitting(true)

    try {
      await createDataset(payload)
      setIsDialogOpen(false)
      setTableRefreshKey((currentKey) => currentKey + 1)
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to create dataset'))
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleDeleteDataset = async () => {
    if (!datasetPendingDelete) {
      return
    }

    setIsDeleting(true)

    try {
      await deleteDataset(datasetPendingDelete.id, deleteVideos)
      setDatasetPendingDelete(null)
      setTableRefreshKey((currentKey) => currentKey + 1)
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to delete dataset'))
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <>
      <div className="grid gap-[16.2px]">
        <section className={panelClass}>
          <DatasetTable
            actions={isAdmin ? actions : undefined}
            refreshKey={tableRefreshKey}
            onDatasetClick={handleOpenDataset}
          />

          <footer className="flex justify-end gap-2.5 border-t border-slate-400/10 bg-[#070b12]/35 px-[22px] py-4 max-[720px]:grid max-[720px]:justify-stretch">
            <button
              className={`${secondaryButtonClass} max-[720px]:w-full`}
              type="button"
              onClick={() => setIsImportDialogOpen(true)}
            >
              Import Dataset
            </button>
            <button
              className={`${primaryButtonClass} max-[720px]:w-full`}
              type="button"
              onClick={() => setIsDialogOpen(true)}
            >
              Add Dataset
            </button>
          </footer>
        </section>

        <section className={panelClass}>
          <ImportDatasetJobsTable
            refreshKey={importsRefreshKey}
            onDatasetsChanged={refreshDatasets}
            onOpenDataset={handleOpenDatasetById}
          />
        </section>
      </div>

      {isImportDialogOpen ? (
        <ImportDatasetDialog
          onCancel={() => setIsImportDialogOpen(false)}
          onImported={() => {
            setIsImportDialogOpen(false)
            setImportsRefreshKey((currentKey) => currentKey + 1)
          }}
        />
      ) : null}

      {isDialogOpen ? (
        <DatasetEditorDialog
          isSubmitting={isSubmitting}
          onCancel={() => setIsDialogOpen(false)}
          onSubmit={handleCreateDataset}
        />
      ) : null}

      {datasetPendingDelete ? (
        <ConfirmDeleteDialog
          sectionLabel="Deleting Dataset"
          description={
            <div className="grid gap-3">
              <p className="m-0">
                Delete{' '}
                <span className="font-semibold text-[#f5f7fb]">
                  {datasetPendingDelete.name}
                </span>
                ? Finished exports of this dataset are kept.
              </p>
              <label className={`${summaryPillClass} cursor-pointer gap-2 justify-self-start`}>
                <input
                  type="checkbox"
                  className="accent-rose-400"
                  checked={deleteVideos}
                  disabled={isDeleting}
                  onChange={(event) => setDeleteVideos(event.target.checked)}
                />
                Also delete all videos in this dataset
              </label>
              {deleteVideos ? (
                <p className="m-0 text-rose-300">
                  Their clips, motion data and video files will be deleted too. This cannot be
                  undone.
                </p>
              ) : (
                <p className="m-0">The videos stay, without a dataset.</p>
              )}
            </div>
          }
          isDeleting={isDeleting}
          onCancel={() => {
            if (!isDeleting) {
              setDatasetPendingDelete(null)
            }
          }}
          onDelete={handleDeleteDataset}
        />
      ) : null}
    </>
  )
}
