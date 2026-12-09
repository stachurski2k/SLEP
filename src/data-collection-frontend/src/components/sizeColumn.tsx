import type { CustomTableColumn } from './CustomTable'

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB']

export function formatBytes(bytes: number) {
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${unit === 0 ? value : value.toFixed(1)} ${UNITS[unit]}`
}

// Column with the storage a row takes in S3; "—" (explained by missingTitle) while it is unknown.
export function sizeColumn<Row>(
  getSize: (row: Row) => number | null | undefined,
  missingTitle: string,
  getTitle?: (row: Row) => string | undefined,
): CustomTableColumn<Row> {
  return {
    id: 'size',
    header: 'Size',
    className: 'w-28 whitespace-nowrap text-[#a8b0c3] [font-variant-numeric:tabular-nums]',
    render: (row) => {
      const size = getSize(row)
      return size == null ? (
        <span className="text-[#738099]" title={missingTitle}>
          —
        </span>
      ) : (
        <span title={getTitle?.(row)}>{formatBytes(size)}</span>
      )
    },
  }
}
