// Błędy dostępu do kamery (getUserMedia) z komunikatem, co uczeń może z nimi zrobić.
export type CameraProblem = 'denied' | 'missing' | 'busy' | 'unsupported' | 'other'

export const cameraProblemMessage: Record<CameraProblem, string> = {
  denied: 'Camera access is blocked. Click the camera icon in the address bar, allow access, then press Try again.',
  missing: 'No camera found. Connect a camera and press Try again.',
  busy: 'The camera is used by another app or browser tab. Close it and press Try again.',
  unsupported: 'This browser cannot use the camera on this page. Open the app over HTTPS in a current browser.',
  other: 'Could not start the camera. Check the camera and press Try again.',
}

export function cameraSupported() {
  return typeof navigator.mediaDevices?.getUserMedia === 'function'
}

export function cameraProblem(error: unknown): CameraProblem {
  if (!(error instanceof DOMException)) return 'other'
  switch (error.name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return 'denied'
    case 'NotFoundError':
    case 'OverconstrainedError':
      return 'missing'
    case 'NotReadableError':
    case 'AbortError':
      return 'busy'
    default:
      return 'other'
  }
}

/**
 * Wywołuje onGranted, gdy użytkownik zezwoli na kamerę (np. ikoną w pasku adresu), bez przeładowania
 * strony. Przeglądarki bez Permissions API dla kamery zostają przy przycisku Try again.
 */
export function watchCameraPermission(onGranted: () => void): () => void {
  let status: PermissionStatus | null = null
  let active = true
  const onChange = () => {
    if (status?.state === 'granted') onGranted()
  }
  navigator.permissions
    ?.query({ name: 'camera' as PermissionName })
    .then((result) => {
      if (!active) return
      status = result
      status.addEventListener('change', onChange)
    })
    .catch(() => undefined)
  return () => {
    active = false
    status?.removeEventListener('change', onChange)
  }
}
