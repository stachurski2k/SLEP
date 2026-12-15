import type { Dataset, Video } from './actions'

export type Page =
  | 'editor'
  | 'dataset-manager'
  | 'gesture-class'
  | 'gesture-type'
  | 'exports'
  | 'unassigned-videos'
  | 'video-explorer'
  | 'users'

export type DatasetRouteState = {
  dataset?: Dataset
}

export type EditorRouteState = {
  dataset?: Dataset
  video?: Video
  // Page of the dataset's video table that holds `video` (0-based).
  videoPage?: number
}

export const routes = {
  editor: '/',
  datasets: '/datasets',
  gestureClasses: '/gesture-classes',
  gestureTypes: '/gesture-types',
  exports: '/exports',
  unassignedVideos: '/videos/unassigned',
  datasetVideos: '/datasets/:datasetId/videos',
  datasetRecord: '/datasets/:datasetId/record',
  users: '/users',
} as const

export const navRoutes: Array<{
  page: Exclude<Page, 'video-explorer'>
  label: string
  // One character shown in the tile before the label, like the icons of LL and the docs.
  icon: string
  path: string
  end?: boolean
  // Shown only to administrators.
  adminOnly?: boolean
}> = [
  // U+FE0E keeps ▶ a text glyph (some systems draw it as a colour emoji).
  { page: 'editor', label: 'Video editor', icon: '▶\uFE0E', path: routes.editor, end: true },
  { page: 'dataset-manager', label: 'Dataset Manager', icon: '▤', path: routes.datasets },
  { page: 'unassigned-videos', label: 'Unassigned Videos', icon: '◫', path: routes.unassignedVideos },
  { page: 'gesture-class', label: 'Gesture Class', icon: '◈', path: routes.gestureClasses },
  { page: 'gesture-type', label: 'Gesture Types', icon: '◇', path: routes.gestureTypes },
  { page: 'exports', label: 'Exports', icon: '⤓', path: routes.exports },
  { page: 'users', label: 'Users', icon: '◉', path: routes.users, adminOnly: true },
]

export function getDatasetVideosPath(datasetId: number) {
  return `/datasets/${datasetId}/videos`
}

export function getDatasetRecordPath(datasetId: number) {
  return `/datasets/${datasetId}/record`
}
