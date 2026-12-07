import { useEffect, useMemo, useState } from 'react'
import type { Key, ReactNode } from 'react'
import { toast } from 'sonner'
import { requestJson } from '../actions'
import { panelLabelClass, summaryPillClass } from '../ui/classes'

const tableHeaderCellClass =
  'border-b border-slate-400/10 bg-[#070b12]/50 px-[18px] py-4 text-left align-top text-xs font-semibold tracking-[0.12em] text-[#738099] uppercase'
const tableActionHeaderCellClass = `${tableHeaderCellClass} w-16 text-right`
const tableBodyCellClass =
  'border-b border-slate-400/10 px-[18px] py-4 align-top'
const actionButtonClass =
  'inline-flex h-9 w-9 cursor-pointer items-center justify-center rounded-[12px] border border-slate-400/15 bg-slate-400/5 text-[#738099] transition duration-150 hover:-translate-y-px hover:border-emerald-300/35 hover:bg-slate-400/10 hover:text-[#f5f7fb] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-300/60 disabled:cursor-not-allowed disabled:opacity-50'
const selectedRowClass =
  'bg-emerald-300/10 [&>td:first-child]:shadow-[inset_3px_0_0_#3dd9b3]'
const clickableRowClass =
  'cursor-pointer outline-none transition-colors duration-150 hover:bg-slate-400/5 focus-visible:bg-slate-400/5 focus-visible:[&>td:first-child]:shadow-[inset_3px_0_0_#3dd9b3]'
const tableHeadingClass =
  'mt-2 mb-0 text-[1.35rem] font-semibold tracking-normal text-[#f5f7fb]'
const tableStateTitleClass =
  'mt-2.5 mb-2 text-[1.05rem] font-semibold tracking-normal text-current'

export type CustomTableColumn<Row> = {
  id: string
  header: string
  render: (row: Row) => ReactNode
  className?: string
  headerClassName?: string
}

export type CustomTableAction<Row> = {
  id: string
  label: string
  onClick: (row: Row) => void | Promise<void>
  icon: ReactNode | ((row: Row) => ReactNode)
  ariaLabel?: (row: Row) => string
  className?: string
  isDisabled?: (row: Row) => boolean
}

type CustomTableProps<Row> = {
  label: string
  heading?: string
  columns: CustomTableColumn<Row>[]
  actions?: CustomTableAction<Row>[]
  url: string
  getRowKey: (row: Row) => Key
  onRowClick?: (row: Row) => void
  onRowsChange?: (rows: Row[]) => void
  rowAriaLabel?: (row: Row) => string
  selectedRowKey?: Key | null
  selectedRowKeys?: Key[]
  refreshKey?: number
  emptyDescription?: string
  tableClassName?: string
}

export default function CustomTable<Row>({
  label,
  heading,
  columns,
  actions = [],
  url,
  getRowKey,
  onRowClick,
  onRowsChange,
  rowAriaLabel,
  selectedRowKey = null,
  selectedRowKeys = [],
  refreshKey = 0,
  emptyDescription,
  tableClassName = 'min-w-[780px]',
}: CustomTableProps<Row>) {
  // Rows remember the URL they came from: a refresh of the same URL keeps showing the current rows
  // instead of the loading state, so polling tables do not flicker.
  const [loaded, setLoaded] = useState<{ url: string; rows: Row[] } | null>(
    null,
  )
  const isLoading = loaded?.url !== url
  const rows = loaded?.rows ?? []
  const normalizedLabel = label.trim()
  const tableHeading = heading?.trim() || toTitleCase(normalizedLabel)
  const selectedKeySet = useMemo(
    () => new Set(selectedRowKeys),
    [selectedRowKeys],
  )

  useEffect(() => {
    let isCancelled = false

    const loadRows = async () => {
      try {
        const nextRows = await requestJson<Row[]>(url)

        if (!isCancelled) {
          setLoaded({ url, rows: nextRows })
          onRowsChange?.(nextRows)
        }
      } catch {
        if (!isCancelled) {
          setLoaded({ url, rows: [] })
          onRowsChange?.([])
          toast.error(`Unable to load ${normalizedLabel}`)
        }
      }
    }

    void loadRows()

    return () => {
      isCancelled = true
    }
  }, [normalizedLabel, onRowsChange, refreshKey, url])

  if (isLoading) {
    return (
      <>
        <TableHeader heading={tableHeading} statusLabel="Loading" />
        <TableState title={`Loading ${normalizedLabel}`} />
      </>
    )
  }

  if (rows.length === 0) {
    return (
      <>
        <TableHeader heading={tableHeading} statusLabel={`0 ${normalizedLabel}`} />
        <TableState
          title={`No ${normalizedLabel} found`}
          description={emptyDescription}
        />
      </>
    )
  }

  const isRowClickable = Boolean(onRowClick)

  return (
    <>
      <TableHeader
        heading={tableHeading}
        statusLabel={`${rows.length} ${normalizedLabel}`}
      />
      <div className="overflow-x-auto">
        <table className={`w-full border-collapse ${tableClassName}`}>
          <thead>
            <tr>
              {columns.map((column) => (
                <th
                  key={column.id}
                  className={[tableHeaderCellClass, column.headerClassName]
                    .filter(Boolean)
                    .join(' ')}
                  scope="col"
                >
                  {column.header}
                </th>
              ))}
              {actions.length > 0 ? (
                <th
                  className={tableActionHeaderCellClass}
                  scope="col"
                  aria-label="Actions"
                />
              ) : null}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={getRowKey(row)}
                className={[
                  '[&:last-child>td]:border-b-0',
                  getRowKey(row) === selectedRowKey ||
                  selectedKeySet.has(getRowKey(row))
                    ? selectedRowClass
                    : '',
                  isRowClickable ? clickableRowClass : '',
                ]
                  .filter(Boolean)
                  .join(' ')}
                tabIndex={isRowClickable ? 0 : undefined}
                role={isRowClickable ? 'button' : undefined}
                aria-label={isRowClickable ? rowAriaLabel?.(row) : undefined}
                onClick={isRowClickable ? () => onRowClick?.(row) : undefined}
                onKeyDown={
                  isRowClickable
                    ? (event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault()
                          onRowClick?.(row)
                        }
                      }
                    : undefined
                }
              >
                {columns.map((column) => (
                  <td
                    key={column.id}
                    className={[tableBodyCellClass, column.className]
                      .filter(Boolean)
                      .join(' ')}
                  >
                    {column.render(row)}
                  </td>
                ))}
                {actions.length > 0 ? (
                  <td className={`${tableBodyCellClass} text-right`}>
                    <div className="inline-flex items-center justify-end gap-2">
                      {actions.map((action) => {
                        const actionIcon =
                          typeof action.icon === 'function'
                            ? action.icon(row)
                            : action.icon

                        return (
                          <button
                            key={action.id}
                            className={[actionButtonClass, action.className]
                              .filter(Boolean)
                              .join(' ')}
                            type="button"
                            aria-label={action.ariaLabel?.(row) ?? action.label}
                            disabled={action.isDisabled?.(row) ?? false}
                            onClick={(event) => {
                              event.stopPropagation()
                              void action.onClick(row)
                            }}
                            onKeyDown={(event) => {
                              event.stopPropagation()
                            }}
                          >
                            {actionIcon}
                          </button>
                        )
                      })}
                    </div>
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

type TableHeaderProps = {
  heading: string
  statusLabel: string
}

function TableHeader({ heading, statusLabel }: TableHeaderProps) {
  return (
    <header className="flex items-start justify-between gap-[18px] border-b border-slate-400/10 px-[22px] py-5 max-[720px]:grid">
      <h2 className={tableHeadingClass}>{heading}</h2>
      <div className={`${summaryPillClass} max-[720px]:w-fit`}>{statusLabel}</div>
    </header>
  )
}

type TableStateProps = {
  title: string
  description?: string
}

function TableState({ title, description }: TableStateProps) {
  return (
    <div className="grid min-h-[220px] place-items-center p-9 text-center text-[#a8b0c3]">
      <div className="max-w-[460px]">
        <p className={panelLabelClass}>Status</p>
        <h3 className={tableStateTitleClass}>{title}</h3>
        {description ? <p className="mb-0">{description}</p> : null}
      </div>
    </div>
  )
}

function toTitleCase(value: string) {
  if (!value) {
    return value
  }

  return value.charAt(0).toUpperCase() + value.slice(1)
}
