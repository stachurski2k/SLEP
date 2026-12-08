import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation } from 'react-router'
import type { Dataset, Video } from '../actions'
import DatasetTable from '../components/DatasetTable'
import VideoEditor from '../components/VideoEditor'
import { VIDEO_PAGE_SIZE_STORAGE_KEY, usePagination } from '../components/usePagination'
import VideoTable from '../components/VideoTable'
import type { EditorRouteState } from '../routes'
import { panelClass, secondaryButtonClass } from '../ui/classes'

function isTextInputTarget(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) {
    return false
  }

  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement ||
    target.isContentEditable
  )
}

export default function EditorPage() {
  const location = useLocation()
  const routeState = location.state as EditorRouteState | null
  const [selectedDataset, setSelectedDataset] = useState<Dataset | null>(
    routeState?.dataset ?? null,
  )
  const [selectedVideo, setSelectedVideo] = useState<Video | null>(
    routeState?.video ?? null,
  )
  const [videos, setVideos] = useState<Video[]>([])
  const [videoTotal, setVideoTotal] = useState(0)
  const videoPagination = usePagination(
    VIDEO_PAGE_SIZE_STORAGE_KEY,
    selectedDataset?.id ?? null,
    routeState?.videoPage ?? 0,
  )
  // Set when W/S crosses a page boundary: which video of the next loaded page to select.
  const pendingSelection = useRef<'first' | 'last' | null>(null)
  const tableHeading = selectedDataset?.name ?? 'Datasets'

  const selectedVideoIndex = useMemo(() => {
    if (!selectedVideo) {
      return -1
    }

    return videos.findIndex((video) => video.id === selectedVideo.id)
  }, [selectedVideo, videos])

  const handleDatasetClick = (dataset: Dataset) => {
    setSelectedDataset(dataset)
    setSelectedVideo(null)
    setVideos([])
  }

  const handleVideosChange = useCallback((nextVideos: Video[]) => {
    const pending = pendingSelection.current
    pendingSelection.current = null
    setVideos(nextVideos)
    setSelectedVideo((currentVideo) => {
      if (nextVideos.length === 0) {
        return currentVideo
      }

      if (pending === 'first') {
        return nextVideos[0]
      }

      if (pending === 'last') {
        return nextVideos[nextVideos.length - 1]
      }

      // The fresh row: its frame rate and landmark status change with a recomputation.
      const currentRow = nextVideos.find((video) => video.id === currentVideo?.id)
      if (currentRow) {
        return currentRow
      }

      // Browsing other pages keeps the video open in the editor.
      return currentVideo ?? nextVideos[0]
    })
  }, [])

  const selectVideoByOffset = useCallback(
    (offset: 1 | -1) => {
      if (videos.length === 0) {
        return
      }

      // The open video is on another page: start from this page.
      if (selectedVideoIndex < 0) {
        setSelectedVideo(offset === 1 ? videos[0] : videos[videos.length - 1])
        return
      }

      const nextIndex = selectedVideoIndex + offset
      const { page, pageSize, onPageChange } = videoPagination

      if (nextIndex >= videos.length) {
        if ((page + 1) * pageSize < videoTotal) {
          pendingSelection.current = 'first'
          onPageChange(page + 1)
        }
        return
      }

      if (nextIndex < 0) {
        if (page > 0) {
          pendingSelection.current = 'last'
          onPageChange(page - 1)
        }
        return
      }

      setSelectedVideo(videos[nextIndex])
    },
    [selectedVideoIndex, videoPagination, videoTotal, videos],
  )

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (
        !selectedDataset ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        isTextInputTarget(event.target)
      ) {
        return
      }

      const key = event.key.toLowerCase()
      if (key === 'w') {
        event.preventDefault()
        selectVideoByOffset(-1)
      }

      if (key === 's') {
        event.preventDefault()
        selectVideoByOffset(1)
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [selectVideoByOffset, selectedDataset])

  return (
    <section className="grid gap-[18px]">
      <VideoEditor video={selectedVideo} />

      {selectedDataset ? (
        <section className={panelClass}>
          <VideoTable
            datasetId={selectedDataset.id}
            heading={tableHeading}
            selectedVideoId={selectedVideo?.id ?? null}
            onVideoClick={setSelectedVideo}
            onRowsChange={handleVideosChange}
            pagination={videoPagination}
            onTotalChange={setVideoTotal}
          />
          <footer className="flex justify-end border-t border-slate-400/10 bg-[#070b12]/35 px-[22px] py-4 max-[720px]:justify-stretch">
            <button
              className={`${secondaryButtonClass} max-[720px]:w-full`}
              type="button"
              onClick={() => {
                setSelectedDataset(null)
                setSelectedVideo(null)
                setVideos([])
              }}
            >
              Change Dataset
            </button>
          </footer>
        </section>
      ) : (
        <section className={panelClass}>
          <DatasetTable onDatasetClick={handleDatasetClick} />
        </section>
      )}
    </section>
  )
}
