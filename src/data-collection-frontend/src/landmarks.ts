// Landmarks extracted by the import worker (MediaPipe hand and pose models), stored in S3 as a .npy file:
// one float32 row per video frame, x, y, z per point, x and y normalized to the frame (0..1).
// Row layout mirrors app/services/landmark_extraction.py in the backend: pose and both hands
// (225 values). Files from before the face mesh was dropped also hold the face (1659 values).

export type LandmarkFrames = {
  frameCount: number
  rowSize: number
  data: Float32Array
}

export type LandmarkLayerId = 'pose' | 'hands'

type LandmarkPart = {
  offset: number
  pointCount: number
  connections: ReadonlyArray<readonly [number, number]>
  color: string
}

const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16],
  [13, 17], [0, 17], [17, 18], [18, 19], [19, 20],
] as const

const POSE_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 7], [0, 4], [4, 5], [5, 6], [6, 8], [9, 10],
  [11, 12], [11, 13], [13, 15], [15, 17], [15, 19], [15, 21], [17, 19],
  [12, 14], [14, 16], [16, 18], [16, 20], [16, 22], [18, 20],
  [11, 23], [12, 24], [23, 24], [23, 25], [24, 26], [25, 27], [26, 28],
  [27, 29], [28, 30], [29, 31], [30, 32], [27, 31], [28, 32],
] as const

export const LANDMARK_LAYER_IDS: LandmarkLayerId[] = ['pose', 'hands']

// Offsets of the left and right hand, in values (3 per point), by row size.
const HAND_OFFSETS: Record<number, [number, number]> = {
  225: [99, 162],
  1659: [1533, 1596],
}

export function isSupportedRowSize(rowSize: number) {
  return rowSize in HAND_OFFSETS
}

function getLayerParts(layer: LandmarkLayerId, rowSize: number): LandmarkPart[] {
  if (layer === 'pose') {
    return [{ offset: 0, pointCount: 33, connections: POSE_CONNECTIONS, color: '#e2e8f0' }]
  }

  const [left, right] = HAND_OFFSETS[rowSize]
  return [
    { offset: left, pointCount: 21, connections: HAND_CONNECTIONS, color: '#3dd9b3' },
    { offset: right, pointCount: 21, connections: HAND_CONNECTIONS, color: '#6b8cff' },
  ]
}

// Frame shown at `seconds`: frame i covers [i / fps, (i + 1) / fps). The small tolerance keeps
// a time stepped to exactly i / fps (float error) on frame i.
export function frameIndexAt(seconds: number, fps: number) {
  return Math.max(0, Math.floor(seconds * fps + 1e-3))
}

// Minimal reader of the NumPy .npy format for a C-ordered 2-D float32 array.
export function parseNpy(buffer: ArrayBuffer): LandmarkFrames {
  const bytes = new Uint8Array(buffer)
  const magic = String.fromCharCode(...bytes.subarray(1, 6))
  if (bytes[0] !== 0x93 || magic !== 'NUMPY') {
    throw new Error('Not a .npy file')
  }

  const view = new DataView(buffer)
  const major = bytes[6]
  const headerLength = major === 1 ? view.getUint16(8, true) : view.getUint32(8, true)
  const headerStart = major === 1 ? 10 : 12
  const header = new TextDecoder('latin1').decode(
    bytes.subarray(headerStart, headerStart + headerLength),
  )

  if (!/'descr':\s*'<f4'/.test(header) || /'fortran_order':\s*True/.test(header)) {
    throw new Error(`Unsupported .npy layout: ${header}`)
  }
  const shape = /'shape':\s*\((\d+),\s*(\d+)\)/.exec(header)
  if (!shape) {
    throw new Error(`Unsupported .npy shape: ${header}`)
  }

  const frameCount = Number(shape[1])
  const rowSize = Number(shape[2])
  const dataStart = headerStart + headerLength
  const length = frameCount * rowSize
  // NumPy pads the header to a multiple of 64 bytes, so the data is float32-aligned.
  const data =
    dataStart % 4 === 0
      ? new Float32Array(buffer, dataStart, length)
      : new Float32Array(buffer.slice(dataStart, dataStart + length * 4))

  return { frameCount, rowSize, data }
}

export type ContentRect = { x: number; y: number; width: number; height: number }

// A part not detected in the frame is NaN; files from the former holistic extraction hold zeros.
function isDetected(data: Float32Array, start: number, pointCount: number) {
  for (let index = 0; index < pointCount * 3; index += 3) {
    const x = data[start + index]
    const y = data[start + index + 1]
    if (Number.isFinite(x) && Number.isFinite(y) && (x !== 0 || y !== 0)) {
      return true
    }
  }
  return false
}

export function drawLandmarkFrame(
  context: CanvasRenderingContext2D,
  frames: LandmarkFrames,
  frameIndex: number,
  layers: LandmarkLayerId[],
  rect: ContentRect,
  pixelRatio: number,
) {
  const row = Math.min(frameIndex, frames.frameCount - 1) * frames.rowSize
  const { data } = frames
  const pointX = (start: number, point: number) => rect.x + data[start + point * 3] * rect.width
  const pointY = (start: number, point: number) =>
    rect.y + data[start + point * 3 + 1] * rect.height

  for (const layer of layers) {
    for (const part of getLayerParts(layer, frames.rowSize)) {
      const start = row + part.offset
      if (!isDetected(data, start, part.pointCount)) {
        continue
      }

      context.strokeStyle = part.color
      context.fillStyle = part.color
      context.lineWidth = 2 * pixelRatio
      context.globalAlpha = 0.85

      context.beginPath()
      for (const [from, to] of part.connections) {
        context.moveTo(pointX(start, from), pointY(start, from))
        context.lineTo(pointX(start, to), pointY(start, to))
      }
      context.stroke()

      const size = 4 * pixelRatio
      for (let point = 0; point < part.pointCount; point += 1) {
        context.fillRect(
          pointX(start, point) - size / 2,
          pointY(start, point) - size / 2,
          size,
          size,
        )
      }
    }
  }
  context.globalAlpha = 1
}
