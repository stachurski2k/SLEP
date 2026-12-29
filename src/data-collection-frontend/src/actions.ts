import { authFetch } from './auth'
import type { AuthUser, UserRef, UserRole } from './auth'

const API_BASE_URL = ''

export type Dataset = {
  id: number
  name: string
  description: string
  created_by: UserRef | null
  // Bytes of the measured videos and landmark files in S3; null when none is measured (lists only).
  size_bytes?: number | null
}

export type DatasetPayload = {
  name: string
  description: string
}

export type Video = {
  id: number
  name: string
  filepath: string
  // Average frame rate; places landmark row i at i / fps only when the landmarks have no frame
  // times (computed before they were stored). 0 when unknown.
  fps: number
  // Length of the video file; 0 when unknown.
  total_length_seconds: number
  // Latest landmark recomputation; null when the landmarks were never recomputed.
  landmarks_job: LandmarkJob | null
  created_by: UserRef | null
  // Bytes in S3; null until an import or a landmark recomputation measures them.
  size_bytes: number | null
  // Only in video lists.
  landmarks_size_bytes?: number | null
  // Only in video lists; 0 when the video is not labeled yet.
  clips_count?: number
}

export type LandmarkJobStatus = 'in_queue' | 'processing' | 'done' | 'error'

export type LandmarkJob = {
  id: number
  video_id: number
  status: LandmarkJobStatus
  error_message: string | null
  created_at: string
  updated_at: string
}

export function isLandmarkJobActive(job: LandmarkJob | null) {
  return job?.status === 'in_queue' || job?.status === 'processing'
}

export type VideoLandmarks = {
  id: number
  filepath: string
  // Frame times (.npy, seconds per landmark row); null for landmarks computed before they were stored.
  timestamps_filepath: string | null
}

export type ImportVideoJobPayload = {
  video_name: string
  video_filepath: string
  video_description: string
  dataset_id: number
}

export type ImportVideoUploadPayload = {
  video_name: string
  video_file: File
  video_description: string
  dataset_id: number
}

export type UploadUrlPayload = {
  s3_key: string
  content_type: string
  expires_in?: number
}

export type UploadUrlResponse = {
  url: string
  key: string
  expires_in: number
}

export type DownloadUrlPayload = {
  s3_key: string
  expires_in?: number
}

export type DownloadUrlResponse = {
  url: string
}

export type GestureClass = {
  id: number
  name: string
}

export type GestureClassPayload = {
  name: string
}

export type GestureType = {
  id: number
  name: string
}

export type GestureTypePayload = {
  name: string
}

export type VideoClip = {
  id: number
  start_frame_index: number
  end_frame_index: number
  gesture_class: GestureClass
  gesture_type: GestureType
  // Who created or last edited the clip.
  owner: UserRef | null
}

export type VideoClipPayload = {
  start_frame_index: number
  end_frame_index: number
  gesture_class_id: number
  gesture_type_id: number
}

// Error with the API's own message ("detail"), when the response has one.
export class ApiError extends Error {
  readonly detail: string | null

  constructor(status: number, detail: string | null) {
    super(detail ?? `Request failed with status ${status}`)
    this.detail = detail
  }
}

async function throwApiError(response: Response): Promise<never> {
  const body = await response.json().catch(() => null)
  const detail = typeof body?.detail === 'string' ? body.detail : null
  throw new ApiError(response.status, detail)
}

// API message for a toast, or the fallback when the API gave none (e.g. a 500).
export function apiErrorMessage(error: unknown, fallback: string) {
  return error instanceof ApiError && error.detail ? error.detail : fallback
}

export async function requestJson<T>(
  path: string,
  options?: RequestInit,
): Promise<T> {
  const response = await authFetch(`${API_BASE_URL}${path}`, options)

  if (!response.ok) {
    await throwApiError(response)
  }

  return response.json() as Promise<T>
}

// For paged lists: the rows of one page and the number of all rows (X-Total-Count header).
export async function requestPage<T>(
  path: string,
): Promise<{ rows: T[]; total: number | null }> {
  const response = await authFetch(`${API_BASE_URL}${path}`)

  if (!response.ok) {
    await throwApiError(response)
  }

  const total = response.headers.get('X-Total-Count')
  return {
    rows: (await response.json()) as T[],
    total: total === null ? null : Number(total),
  }
}

async function request(
  path: string,
  options?: RequestInit,
): Promise<void> {
  const response = await authFetch(`${API_BASE_URL}${path}`, options)

  if (!response.ok) {
    await throwApiError(response)
  }
}

export function getDatasets() {
  return requestJson<Dataset[]>('/api/v1/datasets/')
}

export function getDataset(datasetId: number) {
  return requestJson<Dataset>(`/api/v1/datasets/${datasetId}`)
}

export type ClassClipCount = {
  id: number
  name: string
  clips_count: number
}

export type DatasetStats = {
  videos_count: number
  clips_count: number
  videos_without_clips_count: number
  // Bytes of the measured videos and landmark files; null when none is measured.
  size_bytes: number | null
  // Videos whose size is not measured yet (not in size_bytes).
  unmeasured_videos_count: number
  // Only the classes with clips in the dataset, fewest clips first.
  classes: ClassClipCount[]
}

export function getDatasetStats(datasetId: number) {
  return requestJson<DatasetStats>(`/api/v1/datasets/${datasetId}/stats`)
}

export function getVideos({
  page,
  limit,
  datasetId,
}: {
  page: number
  limit: number
  datasetId: number | null
}) {
  const params = new URLSearchParams({
    page: String(page),
    limit: String(limit),
  })

  if (datasetId !== null) {
    params.set('dataset_id', String(datasetId))
  }

  return requestJson<Video[]>(`/api/v1/videos/?${params.toString()}`)
}

export type ImportVideoJobStatus = 'in_queue' | 'processing' | 'done' | 'error'

export type ImportVideoJob = {
  id: number
  status: ImportVideoJobStatus
  created_at: string
  updated_at: string
  video_name: string
  video_filepath: string
  dataset_id: number | null
  error_message: string | null
  video_id: number | null
}

export function createImportVideoJob(payload: ImportVideoJobPayload) {
  return requestJson<unknown>('/api/v1/import-video-jobs/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export type RecordingUploadPayload = {
  video: Blob
  filename: string
  video_name: string
  video_description?: string
  dataset_id: number
  gesture_class_id: number
  gesture_type_id: number
  clip_start_seconds: number
  clip_end_seconds: number
  duration_seconds: number
}

// Uploads through the API (not a presigned URL) and creates the import job with its clip.
export function uploadRecording({ video, filename, ...fields }: RecordingUploadPayload) {
  const formData = new FormData()
  Object.entries(fields).forEach(([key, value]) => {
    if (value !== undefined) formData.append(key, String(value))
  })
  formData.append('video', video, filename)

  return requestJson<unknown>('/api/v1/import-video-jobs/upload', {
    method: 'POST',
    body: formData,
  })
}

export function getUploadUrl(payload: UploadUrlPayload) {
  return requestJson<UploadUrlResponse>('/api/v1/s3/upload-url', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export function getDownloadUrl(payload: DownloadUrlPayload) {
  return requestJson<DownloadUrlResponse>('/api/v1/s3/download-url', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

// All or none: 409 when one of the videos is already being recomputed.
export function recomputeLandmarks(videoIds: number[]) {
  return requestJson<LandmarkJob[]>('/api/v1/videos/recompute-landmarks', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ video_ids: videoIds }),
  })
}

// Every video of the dataset; those already being recomputed are left out of the returned jobs.
export function recomputeDatasetLandmarks(datasetId: number) {
  return requestJson<LandmarkJob[]>(`/api/v1/datasets/${datasetId}/recompute-landmarks`, {
    method: 'POST',
  })
}

export function getVideoLandmarks(videoId: number) {
  return requestJson<VideoLandmarks[]>(`/api/v1/videos/${videoId}/landmarks`)
}

// Downloads the .npy file of landmarks straight from S3 through a presigned URL.
export async function downloadLandmarksFile(s3Key: string) {
  const { url } = await getDownloadUrl({ s3_key: s3Key })
  const response = await fetch(url)

  if (!response.ok) {
    throw new Error(`Unable to download landmarks (${response.status})`)
  }

  return response.arrayBuffer()
}

export async function uploadFileToSignedUrl(
  url: string,
  file: File,
  contentType: string,
) {
  const response = await fetch(url, {
    method: 'PUT',
    headers: {
      'Content-Type': contentType,
    },
    body: file,
  })

  if (!response.ok) {
    throw new Error(`Upload failed with status ${response.status}`)
  }
}

// Like uploadFileToSignedUrl, reporting the share sent so far (0..1); for large files.
export function uploadFileWithProgress(
  url: string,
  file: File,
  contentType: string,
  onProgress: (fraction: number) => void,
) {
  return new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    xhr.setRequestHeader('Content-Type', contentType)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total)
    }
    xhr.onload = () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve()
        : reject(new Error(`Upload failed with status ${xhr.status}`))
    xhr.onerror = () => reject(new Error('Upload failed'))
    xhr.send(file)
  })
}

export type ImportDatasetJob = {
  id: number
  status: ImportVideoJobStatus
  created_at: string
  updated_at: string
  archive_name: string
  dataset_name: string
  dataset_id: number | null
  video_count: number | null
  created_class_count: number | null
  error_message: string | null
  // Import jobs of the archive's videos: queued or processing, done, failed.
  videos_pending: number
  videos_done: number
  videos_failed: number
}

export type ImportDatasetPayload = {
  archive_filepath: string
  archive_name: string
  dataset_name: string
  dataset_description: string
}

// The worker unpacks the archive into a new dataset (one folder per gesture class).
export function createImportDatasetJob(payload: ImportDatasetPayload) {
  return requestJson<ImportDatasetJob>('/api/v1/import-dataset-jobs/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export function createDataset(payload: DatasetPayload) {
  return requestJson<Dataset>('/api/v1/datasets/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export function updateDataset(datasetId: number, payload: DatasetPayload) {
  return requestJson<Dataset>(`/api/v1/datasets/${datasetId}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

// Adds videos without a dataset to the dataset (moving videos between datasets is refused).
export function assignVideosToDataset(datasetId: number, videoIds: number[]) {
  return request(`/api/v1/datasets/${datasetId}/videos`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ video_ids: videoIds }),
  })
}

// Without deleteVideos the dataset's videos stay, without a dataset.
export function deleteDataset(datasetId: number, deleteVideos = false) {
  return request(`/api/v1/datasets/${datasetId}?delete_videos=${deleteVideos}`, {
    method: 'DELETE',
    headers: {
      Accept: '*/*',
    },
  })
}

export function getGestureClasses() {
  return requestJson<GestureClass[]>('/api/v1/gesture-classes/')
}

export function deleteGestureClass(gestureClassId: number) {
  return request(`/api/v1/gesture-classes/${gestureClassId}`, {
    method: 'DELETE',
    headers: {
      Accept: '*/*',
    },
  })
}

export function createGestureClass(payload: GestureClassPayload) {
  return requestJson<GestureClass>('/api/v1/gesture-classes/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export function updateGestureClass(
  gestureClassId: number,
  payload: GestureClassPayload,
) {
  return requestJson<GestureClass>(`/api/v1/gesture-classes/${gestureClassId}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export function getGestureTypes() {
  return requestJson<GestureType[]>('/api/v1/gesture-types/')
}

export function deleteGestureType(gestureTypeId: number) {
  return request(`/api/v1/gesture-types/${gestureTypeId}`, {
    method: 'DELETE',
    headers: {
      Accept: '*/*',
    },
  })
}

export function createGestureType(payload: GestureTypePayload) {
  return requestJson<GestureType>('/api/v1/gesture-types/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export function createVideoClip(videoId: number, payload: VideoClipPayload) {
  return requestJson<VideoClip>(`/api/v1/videos/${videoId}/clips`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export function updateVideoClip(clipId: number, payload: VideoClipPayload) {
  return requestJson<VideoClip>(`/api/v1/videos/clips/${clipId}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

// Deletes the video with its clips and motion data, and its files in storage.
export function deleteVideo(videoId: number) {
  return request(`/api/v1/videos/${videoId}`, {
    method: 'DELETE',
    headers: {
      Accept: '*/*',
    },
  })
}

// Deletes several videos like deleteVideo; all or none.
export function deleteVideos(videoIds: number[]) {
  return request('/api/v1/videos/bulk-delete', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ video_ids: videoIds }),
  })
}

export function deleteVideoClip(clipId: number) {
  return request(`/api/v1/videos/clips/${clipId}`, {
    method: 'DELETE',
    headers: {
      Accept: '*/*',
    },
  })
}

export function updateGestureType(
  gestureTypeId: number,
  payload: GestureTypePayload,
) {
  return requestJson<GestureType>(`/api/v1/gesture-types/${gestureTypeId}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })
}

export type ExportDatasetJobStatus = 'in_queue' | 'processing' | 'done' | 'error'

// sequences: whole recordings with their clips (the only format of new exports); raw and training
// are former clip-only formats, still shown for finished exports.
export type ExportFormat = 'sequences' | 'raw' | 'training'

export type ExportDatasetJob = {
  id: number
  // null once the dataset was deleted; finished exports stay
  original_dataset_id: number | null
  dataset_name: string
  status: ExportDatasetJobStatus
  format: ExportFormat
  created_at: string
  updated_at: string
  error_message: string | null
  exported_dataset_id: number | null
  created_by: UserRef | null
  // Bytes of the zip; null before the export is done and for exports made before sizes were stored.
  size_bytes: number | null
}

export function createExportDatasetJob(datasetId: number) {
  return requestJson<ExportDatasetJob>('/api/v1/export-dataset-jobs/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ original_dataset_id: datasetId }),
  })
}

export function getExportDownloadUrl(jobId: number) {
  return requestJson<DownloadUrlResponse>(
    `/api/v1/export-dataset-jobs/${jobId}/download-url`,
  )
}

export function deleteExportDatasetJob(jobId: number) {
  return request(`/api/v1/export-dataset-jobs/${jobId}`, {
    method: 'DELETE',
    headers: {
      Accept: '*/*',
    },
  })
}

export function setUserRole(userId: number, role: UserRole) {
  return requestJson<AuthUser>(`/api/v1/users/${userId}/role`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ role }),
  })
}
