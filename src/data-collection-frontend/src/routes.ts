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
  path: string
  end?: boolean
  // Shown only to administrators.
  adminOnly?: boolean
}> = [
  { page: 'editor', label: 'Video editor', path: routes.editor, end: true },
  { page: 'dataset-manager', label: 'Dataset Manager', path: routes.datasets },
  { page: 'unassigned-videos', label: 'Unassigned Videos', path: routes.unassignedVideos },
  { page: 'gesture-class', label: 'Gesture Class', path: routes.gestureClasses },
  { page: 'gesture-type', label: 'Gesture Types', path: routes.gestureTypes },
  { page: 'exports', label: 'Exports', path: routes.exports },
  { page: 'users', label: 'Users', path: routes.users, adminOnly: true },
]

// Language learning runs next to this app (docker-compose.yml, HTTPS port 3443).
export const languageLearningLoginUrl = `https://${window.location.hostname}:3443/login`

export function getDatasetVideosPath(datasetId: number) {
  return `/datasets/${datasetId}/videos`
}

export function getDatasetRecordPath(datasetId: number) {
  return `/datasets/${datasetId}/record`
}
