import { useCallback, useMemo, useState } from 'react'

export const PAGE_SIZE_OPTIONS = [12, 24, 48, 96]
// Shared by the video tables of the dataset page and the editor.
export const VIDEO_PAGE_SIZE_STORAGE_KEY = 'videoTable.pageSize'
export const CLIP_PAGE_SIZE_STORAGE_KEY = 'clipTable.pageSize'
const DEFAULT_PAGE_SIZE = 12

export type Pagination = {
  // 0-based page index
  page: number
  pageSize: number
  onPageChange: (page: number) => void
  onPageSizeChange: (pageSize: number) => void
}

function readPageSize(storageKey: string) {
  try {
    const stored = Number(window.localStorage.getItem(storageKey))
    return PAGE_SIZE_OPTIONS.includes(stored) ? stored : DEFAULT_PAGE_SIZE
  } catch {
    return DEFAULT_PAGE_SIZE
  }
}

// Page and page size of a paged table. The page goes back to the first one whenever `resetKey`
// changes (e.g. another dataset); the page size is remembered in the browser under `storageKey`.
export function usePagination(storageKey: string, resetKey: unknown, initialPage = 0) {
  const [pageState, setPageState] = useState({ resetKey, page: initialPage })
  const [pageSize, setPageSizeState] = useState(() => readPageSize(storageKey))
  const page = Object.is(pageState.resetKey, resetKey) ? pageState.page : 0

  const onPageChange = useCallback(
    (nextPage: number) => setPageState({ resetKey, page: Math.max(0, nextPage) }),
    [resetKey],
  )

  const onPageSizeChange = useCallback(
    (nextPageSize: number) => {
      setPageSizeState(nextPageSize)
      setPageState({ resetKey, page: 0 })
      try {
        window.localStorage.setItem(storageKey, String(nextPageSize))
      } catch {
        // The size is only a convenience; it is fine when it cannot be remembered.
      }
    },
    [resetKey, storageKey],
  )

  return useMemo<Pagination>(
    () => ({ page, pageSize, onPageChange, onPageSizeChange }),
    [onPageChange, onPageSizeChange, page, pageSize],
  )
}
