import { useCallback, useEffect, useMemo, useState } from 'react'
import type { Key } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import {
  apiErrorMessage,
  createExportDatasetJob,
  createImportVideoJob,
  deleteVideo,
  getDataset,
  getDownloadUrl,
  getUploadUrl,
  recomputeDatasetLandmarks,
  recomputeLandmarks,
  uploadFileToSignedUrl,
} from '../actions'
import type { Dataset, ExportFormat, ImportVideoUploadPayload, Video } from '../actions'
import ConfirmDeleteDialog from '../components/ConfirmDeleteDialog'
import DatasetStats from '../components/DatasetStats'
import ImportJobsTable from '../components/ImportJobsTable'
import type { CustomTableAction } from '../components/CustomTable'
import TrashIcon from '../components/icons/TrashIcon'
import ImportVideoDialog from '../components/ImportVideoDialog'
import { VIDEO_PAGE_SIZE_STORAGE_KEY, usePagination } from '../components/usePagination'
import VideoTable from '../components/VideoTable'
import { getDatasetRecordPath, routes } from '../routes'
import type { DatasetRouteState, EditorRouteState } from '../routes'
import {
  fieldLabelClass,
  panelClass,
  panelLabelClass,
  primaryButtonClass,
  secondaryButtonClass,
} from '../ui/classes'

const detailPanelClass =
  'border-t border-slate-400/10 bg-[#070b12]/20 p-[18px] lg:border-t-0 lg:border-l'
const detailTitleClass =
  'mt-2.5 mb-[18px] text-[1.05rem] font-semibold tracking-normal text-[#f5f7fb] [overflow-wrap:anywhere]'
const detailValueClass =
  'mt-1 mb-0 text-[#a8b0c3] [overflow-wrap:anywhere]'

export default function DatasetVideosPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { datasetId } = useParams()
  const routeState = location.state as DatasetRouteState | null
  const parsedDatasetId = Number(datasetId)
  // Loaded from the API (also after a reload or an edit); until then the one passed by the link.
  const [loadedDataset, setLoadedDataset] = useState<Dataset | null>(null)
  const dataset =
    loadedDataset?.id === parsedDatasetId
      ? loadedDataset
      : routeState?.dataset?.id === parsedDatasetId
        ? routeState.dataset
        : null
  const [isDialogOpen, setIsDialogOpen] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isExporting, setIsExporting] = useState(false)
  const [exportFormat, setExportFormat] = useState<ExportFormat>('raw')
  const [tableRefreshKey, setTableRefreshKey] = useState(0)
  const [selectedVideoState, setSelectedVideoState] = useState<{
    datasetId: number
    video: Video | null
  }>({
    datasetId: parsedDatasetId,
    video: null,
  })
  const [videoPendingDelete, setVideoPendingDelete] = useState<Video | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [isPreviewLoading, setIsPreviewLoading] = useState(false)
  const [checkedVideoIds, setCheckedVideoIds] = useState<Key[]>([])
  const videoPagination = usePagination(VIDEO_PAGE_SIZE_STORAGE_KEY, parsedDatasetId)
  const [isRecomputing, setIsRecomputing] = useState(false)

  useEffect(() => {
    if (!Number.isInteger(parsedDatasetId)) {
      return
    }
    let isCurrent = true
    getDataset(parsedDatasetId)
      .then((nextDataset) => {
        if (isCurrent) {
          setLoadedDataset(nextDataset)
        }
      })
      .catch((error: unknown) => {
        if (isCurrent) {
          toast.error(apiErrorMessage(error, 'Unable to load the dataset'))
        }
      })
    return () => {
      isCurrent = false
    }
  }, [parsedDatasetId])
  const selectedVideo =
    selectedVideoState.datasetId === parsedDatasetId
      ? selectedVideoState.video
      : null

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

  useEffect(() => {
    if (!selectedVideo) {
      setPreviewUrl(null)
      setIsPreviewLoading(false)
      return
    }

    let isCancelled = false

    setPreviewUrl(null)
    setIsPreviewLoading(true)

    void getDownloadUrl({ s3_key: selectedVideo.filepath })
      .then((response) => {
        if (isCancelled) {
          return
        }

        setPreviewUrl(response.url)
      })
      .catch(() => {
        if (isCancelled) {
          return
        }

        toast.error('Unable to load video preview')
      })
      .finally(() => {
        if (isCancelled) {
          return
        }

        setIsPreviewLoading(false)
      })

    return () => {
      isCancelled = true
    }
  }, [selectedVideo])

  // Keep only checked videos that are still listed (after a refresh some may be gone).
  const handleVideosChange = useCallback((videos: Video[]) => {
    const listedIds = new Set<Key>(videos.map((video) => video.id))
    setCheckedVideoIds((currentIds) => currentIds.filter((id) => listedIds.has(id)))
  }, [])

  const refreshVideos = useCallback(
    () => setTableRefreshKey((currentValue) => currentValue + 1),
    [],
  )

  if (!Number.isInteger(parsedDatasetId)) {
    toast.error('Invalid dataset ID')
    navigate(routes.datasets, { replace: true })
    return null
  }

  const tableHeading = dataset?.name ?? `Dataset #${parsedDatasetId}`

  const handleImportVideo = async (payload: ImportVideoUploadPayload) => {
    setIsSubmitting(true)

    try {
      const contentType = payload.video_file.type || 'video/mp4'
      const uploadTarget = await getUploadUrl({
        s3_key: buildVideoUploadKey(payload.dataset_id, payload.video_file.name),
        content_type: contentType,
      })

      await uploadFileToSignedUrl(uploadTarget.url, payload.video_file, contentType)
      await createImportVideoJob({
        video_name: payload.video_name,
        video_filepath: uploadTarget.key,
        video_description: payload.video_description,
        dataset_id: payload.dataset_id,
      })

      setTableRefreshKey((currentValue) => currentValue + 1)
      setIsDialogOpen(false)
    } catch {
      toast.error('Unable to upload and import video')
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleExportDataset = async () => {
    setIsExporting(true)

    try {
      await createExportDatasetJob(parsedDatasetId, exportFormat)
      toast.success('Export started', {
        action: { label: 'View exports', onClick: () => navigate(routes.exports) },
      })
    } catch {
      toast.error('Unable to start export')
    } finally {
      setIsExporting(false)
    }
  }

  // The checked videos, or every video of the dataset when none is checked.
  const handleRecomputeLandmarks = async () => {
    setIsRecomputing(true)

    try {
      const jobs =
        checkedVideoIds.length > 0
          ? await recomputeLandmarks(checkedVideoIds.map(Number))
          : await recomputeDatasetLandmarks(parsedDatasetId)
      setCheckedVideoIds([])
      setTableRefreshKey((currentValue) => currentValue + 1)
      toast.success(
        jobs.length === 0
          ? 'All videos are already being recomputed'
          : `Queued landmark recomputation of ${jobs.length} ${jobs.length === 1 ? 'video' : 'videos'}`,
      )
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to recompute landmarks'))
    } finally {
      setIsRecomputing(false)
    }
  }

  const handleDeleteVideo = async () => {
    if (!videoPendingDelete) {
      return
    }

    setIsDeleting(true)

    try {
      await deleteVideo(videoPendingDelete.id)
      if (selectedVideo?.id === videoPendingDelete.id) {
        setSelectedVideoState({ datasetId: parsedDatasetId, video: null })
      }
      setVideoPendingDelete(null)
      setTableRefreshKey((currentValue) => currentValue + 1)
    } catch (error) {
      toast.error(apiErrorMessage(error, 'Unable to delete video'))
    } finally {
      setIsDeleting(false)
    }
  }

  const handleCloseDialog = () => {
    if (isSubmitting) {
      return
    }

    setIsDialogOpen(false)
  }

  const handleOpenInEditor = (video?: Video) => {
    const editorState: EditorRouteState = {
      dataset: dataset ?? {
        id: parsedDatasetId,
        name: tableHeading,
        description: '',
        created_by: null,
      },
      video,
      videoPage: videoPagination.page,
    }

    navigate(routes.editor, {
      state: editorState,
    })
  }

  return (
    <>
      <section className="grid gap-[18px]">
        <DatasetStats
          datasetId={parsedDatasetId}
          dataset={dataset}
          onDatasetChange={setLoadedDataset}
          refreshKey={tableRefreshKey}
        />
        <div
          className={`${panelClass} lg:grid lg:grid-cols-[minmax(0,1fr)_30%] lg:items-start`}
        >
          <div className="min-w-0">
            <VideoTable
              datasetId={parsedDatasetId}
              heading={tableHeading}
              showHeader={false}
              refreshKey={tableRefreshKey}
              actions={videoActions}
              onVideoClick={(video) =>
                setSelectedVideoState({ datasetId: parsedDatasetId, video })
              }
              selectedVideoId={selectedVideo?.id ?? null}
              checkedVideoIds={checkedVideoIds}
              onCheckedVideoIdsChange={setCheckedVideoIds}
              onRowsChange={handleVideosChange}
              pagination={videoPagination}
            />
          </div>

          <aside className={detailPanelClass} aria-label="Selected video details">
            <p className={panelLabelClass}>Details</p>
            {selectedVideo ? (
              <>
                <div className="mt-2.5 mx-auto w-full max-w-[100%] overflow-hidden rounded-[18px] border border-slate-200/10 bg-[#02050b]">
                  {previewUrl ? (
                    <video
                      key={previewUrl}
                      className="block aspect-video w-full bg-black"
                      controls
                      preload="metadata"
                      src={previewUrl}
                    >
                      Your browser does not support video playback.
                    </video>
                  ) : (
                    <div className="flex aspect-video items-center justify-center px-4 text-center text-sm text-[#738099]">
                      {isPreviewLoading ? 'Loading video preview...' : 'Video preview unavailable.'}
                    </div>
                  )}
                </div>
                <h3 className={detailTitleClass}>{selectedVideo.name}</h3>
                <dl className="m-0 grid gap-3.5">
                  <div>
                    <dt className={fieldLabelClass}>ID</dt>
                    <dd className={detailValueClass}>{selectedVideo.id}</dd>
                  </div>
                  <div>
                    <dt className={fieldLabelClass}>File path</dt>
                    <dd className={detailValueClass}>{selectedVideo.filepath}</dd>
                  </div>
                  <div>
                    <dt className={fieldLabelClass}>Dataset</dt>
                    <dd className={detailValueClass}>{tableHeading}</dd>
                  </div>
                </dl>
                <div className="mt-5 flex justify-end">
                  <button
                    className={primaryButtonClass}
                    type="button"
                    onClick={() => handleOpenInEditor(selectedVideo)}
                  >
                    Open in Editor
                  </button>
                </div>
              </>
            ) : (
              <p className="text-[#a8b0c3]">Select a video to inspect it.</p>
            )}
          </aside>
        </div>
        <div className="flex justify-end gap-2.5 max-[720px]:grid">
          <button
            className={`${secondaryButtonClass} max-[720px]:w-full`}
            type="button"
            onClick={() => navigate(routes.datasets)}
          >
            Back to Datasets
          </button>
          <button
            className={`${secondaryButtonClass} max-[720px]:w-full`}
            type="button"
            onClick={() => handleOpenInEditor()}
          >
            Open Dataset in Editor
          </button>
          <button
            className={`${secondaryButtonClass} max-[720px]:w-full`}
            type="button"
            onClick={() => void handleRecomputeLandmarks()}
            disabled={isRecomputing}
            title={
              checkedVideoIds.length > 0
                ? 'Compute the motion data of the checked videos again; their clips keep their place in time'
                : 'Compute the motion data of every video in this dataset again; their clips keep their place in time'
            }
          >
            {isRecomputing
              ? 'Queueing...'
              : checkedVideoIds.length > 0
                ? `Recompute Landmarks (${checkedVideoIds.length})`
                : 'Recompute All Landmarks'}
          </button>
          <select
            className={`${secondaryButtonClass} max-[720px]:w-full`}
            value={exportFormat}
            onChange={(event) => setExportFormat(event.target.value as ExportFormat)}
            aria-label="Export format"
            title="Raw: landmarks as stored (225 values per frame). Training: Features/<class>/*.npy with 144 values per frame, ready for research/test_version."
          >
            <option value="raw">Raw landmarks</option>
            <option value="training">Training format</option>
          </select>
          <button
            className={`${secondaryButtonClass} max-[720px]:w-full`}
            type="button"
            onClick={() => void handleExportDataset()}
            disabled={isExporting}
          >
            {isExporting ? 'Exporting...' : 'Export Dataset'}
          </button>
          <button
            className={`${primaryButtonClass} max-[720px]:w-full`}
            type="button"
            onClick={() => setIsDialogOpen(true)}
          >
            Import Video
          </button>
          <button
            className={`${primaryButtonClass} max-[720px]:w-full`}
            type="button"
            onClick={() =>
              navigate(getDatasetRecordPath(parsedDatasetId), {
                state: { dataset: dataset ?? undefined } satisfies DatasetRouteState,
              })
            }
          >
            Record Video
          </button>
        </div>
        <div className={panelClass}>
          <ImportJobsTable
            datasetId={parsedDatasetId}
            refreshKey={tableRefreshKey}
            onImportFinished={refreshVideos}
          />
        </div>
      </section>

      {isDialogOpen ? (
        <ImportVideoDialog
          datasetId={parsedDatasetId}
          datasetName={tableHeading}
          isSubmitting={isSubmitting}
          onCancel={handleCloseDialog}
          onSubmit={handleImportVideo}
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

function buildVideoUploadKey(datasetId: number, filename: string) {
  const sanitizedFilename = filename
    .replaceAll('\\', '-')
    .replaceAll('/', '-')
    .replace(/\s+/g, '-')

  return `videos/dataset-${datasetId}/${sanitizedFilename}`
}
