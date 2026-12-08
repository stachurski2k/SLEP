import { useCallback, useMemo, useState } from 'react'
import type { Key } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { apiErrorMessage, assignVideosToDataset, deleteVideo, deleteVideos } from '../actions'
import type { Dataset, Video } from '../actions'
import AssignVideosDialog from '../components/AssignVideosDialog'
import ConfirmDeleteDialog from '../components/ConfirmDeleteDialog'
import type { CustomTableAction } from '../components/CustomTable'
import TrashIcon from '../components/icons/TrashIcon'
import VideoTable from '../components/VideoTable'
import { getDatasetVideosPath } from '../routes'
import type { DatasetRouteState } from '../routes'
import { panelClass, primaryButtonClass, secondaryButtonClass } from '../ui/classes'

// Videos without a dataset, e.g. left behind when their dataset was deleted.
export default function UnassignedVideosPage() {
  const navigate = useNavigate()
  const [tableRefreshKey, setTableRefreshKey] = useState(0)
  const [checkedVideoIds, setCheckedVideoIds] = useState<Key[]>([])
  const [isAssignDialogOpen, setIsAssignDialogOpen] = useState(false)
  const [isAssigning, setIsAssigning] = useState(false)
  const [videoPendingDelete, setVideoPendingDelete] = useState<Video | null>(null)
  const [isBulkDeleteOpen, setIsBulkDeleteOpen] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)

  const videoActions = useMemo<CustomTableAction<Video>[]>(
    () => [
      {
        id: 'delete',
        label: 'Delete video',
        ariaLabel: (video) => `Delete video ${video.name}`,
        onClick: (video) => setVideoPendingDelete(video),
        icon: <TrashIcon />,
        className:
          'hover:border-rose-400/40 hover:bg-rose-400/10 hover:text-rose-200 focus-visible:outline-rose-300',
      },
    ],
    [],
  )

  // Keep only checked videos that are still listed (after a refresh some are gone).
  const handleVideosChange = useCallback((videos: Video[]) => {
    const listedIds = new Set<Key>(videos.map((video) => video.id))
    setCheckedVideoIds((currentIds) => currentIds.filter((id) => listedIds.has(id)))
  }, [])

  const toggleVideo = (video: Video) => {
    setCheckedVideoIds((currentIds) =>
      currentIds.includes(video.id)
        ? currentIds.filter((id) => id !== video.id)
        : [...currentIds, video.id],
    )
  }

  const handleAssign = async (dataset: Dataset) => {
    setIsAssigning(true)

    try {
      const count = checkedVideoIds.length
      await assignVideosToDataset(dataset.id, checkedVideoIds.map(Number))
      setIsAssignDialogOpen(false)
      setCheckedVideoIds([])
      setTableRefreshKey((currentKey) => currentKey + 1)
      toast.success(`Added ${count} ${count === 1 ? 'video' : 'videos'} to ${dataset.name}`, {
        action: {
          label: 'Open dataset',
          onClick: () =>
            navigate(getDatasetVideosPath(dataset.id), {
              state: { dataset } satisfies DatasetRouteState,
            }),
        },
      })
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to add videos to the dataset'))
    } finally {
      setIsAssigning(false)
    }
  }

  const handleDeleteVideo = async () => {
    if (!videoPendingDelete) {
      return
    }

    setIsDeleting(true)

    try {
      await deleteVideo(videoPendingDelete.id)
      setVideoPendingDelete(null)
      setTableRefreshKey((currentKey) => currentKey + 1)
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to delete video'))
    } finally {
      setIsDeleting(false)
    }
  }

  const handleDeleteChecked = async () => {
    setIsDeleting(true)

    try {
      const count = checkedVideoIds.length
      await deleteVideos(checkedVideoIds.map(Number))
      setIsBulkDeleteOpen(false)
      setCheckedVideoIds([])
      setTableRefreshKey((currentKey) => currentKey + 1)
      toast.success(`Deleted ${count} ${count === 1 ? 'video' : 'videos'}`)
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to delete videos'))
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <>
      <section className={panelClass}>
        <VideoTable
          datasetId={null}
          heading="Unassigned Videos"
          refreshKey={tableRefreshKey}
          actions={videoActions}
          checkedVideoIds={checkedVideoIds}
          onCheckedVideoIdsChange={setCheckedVideoIds}
          onVideoClick={toggleVideo}
          onRowsChange={handleVideosChange}
          emptyDescription="Every video belongs to a dataset."
        />

        <footer className="flex items-center justify-end gap-2.5 border-t border-slate-400/10 bg-[#070b12]/35 px-[22px] py-4 max-[720px]:grid">
          {checkedVideoIds.length > 0 ? (
            <button
              className={`${secondaryButtonClass} max-[720px]:w-full`}
              type="button"
              onClick={() => setCheckedVideoIds([])}
            >
              Clear selection
            </button>
          ) : null}
          <button
            className={`${secondaryButtonClass} border-rose-400/20 hover:border-rose-400/40 hover:bg-rose-400/10 hover:text-rose-200 max-[720px]:w-full`}
            type="button"
            onClick={() => setIsBulkDeleteOpen(true)}
            disabled={checkedVideoIds.length === 0}
          >
            Delete selected
            {checkedVideoIds.length > 0 ? ` (${checkedVideoIds.length})` : ''}
          </button>
          <button
            className={`${primaryButtonClass} max-[720px]:w-full`}
            type="button"
            onClick={() => setIsAssignDialogOpen(true)}
            disabled={checkedVideoIds.length === 0}
          >
            Add selected to dataset
            {checkedVideoIds.length > 0 ? ` (${checkedVideoIds.length})` : ''}
          </button>
        </footer>
      </section>

      {isAssignDialogOpen ? (
        <AssignVideosDialog
          videoCount={checkedVideoIds.length}
          isSubmitting={isAssigning}
          onCancel={() => {
            if (!isAssigning) {
              setIsAssignDialogOpen(false)
            }
          }}
          onSubmit={handleAssign}
        />
      ) : null}

      {isBulkDeleteOpen ? (
        <ConfirmDeleteDialog
          sectionLabel="Deleting Videos"
          description={
            <div className="grid gap-2">
              <p className="m-0">
                Delete{' '}
                <span className="font-semibold text-[#f5f7fb]">
                  {checkedVideoIds.length}{' '}
                  {checkedVideoIds.length === 1 ? 'video' : 'videos'}
                </span>
                ?
              </p>
              <p className="m-0 text-rose-300">
                Their clips, motion data and video files will be deleted too. This cannot be
                undone.
              </p>
            </div>
          }
          isDeleting={isDeleting}
          onCancel={() => {
            if (!isDeleting) {
              setIsBulkDeleteOpen(false)
            }
          }}
          onDelete={handleDeleteChecked}
        />
      ) : null}

      {videoPendingDelete ? (
        <ConfirmDeleteDialog
          sectionLabel="Deleting Video"
          description={
            <div className="grid gap-2">
              <p className="m-0">
                Delete{' '}
                <span className="font-semibold text-[#f5f7fb]">
                  {videoPendingDelete.name}
                </span>
                ?
              </p>
              <p className="m-0 text-rose-300">
                Its clips, motion data and video file will be deleted too. This cannot be
                undone.
              </p>
            </div>
          }
          isDeleting={isDeleting}
          onCancel={() => {
            if (!isDeleting) {
              setVideoPendingDelete(null)
            }
          }}
          onDelete={handleDeleteVideo}
        />
      ) : null}
    </>
  )
}
