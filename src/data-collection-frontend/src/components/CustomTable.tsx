import { useEffect, useMemo, useRef, useState } from 'react'
import type { Key, ReactNode } from 'react'
import { toast } from 'sonner'
import { requestJson, requestPage } from '../actions'
import { panelLabelClass, summaryPillClass } from '../ui/classes'
import { PAGE_SIZE_OPTIONS } from './usePagination'
import type { Pagination } from './usePagination'

const tableHeaderCellClass =
  'border-b border-slate-400/10 bg-[#070b12]/50 px-[18px] py-2 text-left align-middle text-xs font-semibold tracking-[0.12em] text-[#738099] uppercase'
const tableActionHeaderCellClass = `${tableHeaderCellClass} w-16 text-right`
const tableCheckHeaderCellClass = `${tableHeaderCellClass} w-12 pr-0`
const checkboxClass = 'h-4 w-4 cursor-pointer accent-emerald-400'
// Compact rows: one line of small text, actions and badges sized to fit it.
const tableBodyCellClass =
  'border-b border-slate-400/10 px-[18px] py-[5px] align-middle text-sm leading-5'
// Height of every body row: 5 + 24 (action buttons, the tallest content) + 5 px and the border;
// and of the column header row. A paged table fills its page with empty rows of the same height,
// so the table and the pager below keep their place however many rows the page has.
const BODY_ROW_HEIGHT_PX = 35
const HEADER_ROW_HEIGHT_PX = 33
const bodyRowClass = 'h-[35px]'
const actionButtonClass =
  'inline-flex h-6 w-6 cursor-pointer items-center justify-center rounded-[8px] [&_svg]:h-3.5 [&_svg]:w-3.5 border border-slate-400/15 bg-slate-400/5 text-[#738099] transition duration-150 hover:-translate-y-px hover:border-emerald-300/35 hover:bg-slate-400/10 hover:text-[#f5f7fb] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-300/60 disabled:cursor-not-allowed disabled:opacity-50'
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
  // false leaves out the heading and the row count above the table.
  showHeader?: boolean
  columns: CustomTableColumn<Row>[]
  actions?: CustomTableAction<Row>[]
  url: string
  getRowKey: (row: Row) => Key
  onRowClick?: (row: Row) => void
  onRowsChange?: (rows: Row[]) => void
  rowAriaLabel?: (row: Row) => string
  selectedRowKey?: Key | null
  selectedRowKeys?: Key[]
  // Multi-select: passing onCheckedRowKeysChange adds a checkbox column (with select all).
  checkedRowKeys?: Key[]
  onCheckedRowKeysChange?: (keys: Key[]) => void
  refreshKey?: number
  emptyDescription?: string
  // Shown under the heading in every state (loading, empty, rows), e.g. filters.
  toolbar?: ReactNode
  tableClassName?: string
  // Paged list: `url` requests one page and the API reports all rows in X-Total-Count.
  pagination?: Pagination
  onTotalChange?: (total: number) => void
}

export default function CustomTable<Row>({
  label,
  heading,
  showHeader = true,
  columns,
  actions = [],
  url,
  getRowKey,
  onRowClick,
  onRowsChange,
  rowAriaLabel,
  selectedRowKey = null,
  selectedRowKeys = [],
  checkedRowKeys = [],
  onCheckedRowKeysChange,
  refreshKey = 0,
  emptyDescription,
  toolbar,
  tableClassName = 'min-w-[780px]',
  pagination,
  onTotalChange,
}: CustomTableProps<Row>) {
  // Rows remember the URL they came from: a refresh of the same URL keeps showing the current rows
  // instead of the loading state, so polling tables do not flicker. A paged table also keeps the
  // previous page on screen (dimmed) while the next one loads.
  const [loaded, setLoaded] = useState<{
    url: string
    rows: Row[]
    total: number | null
  } | null>(null)
  const isStale = loaded?.url !== url
  const isLoading = loaded === null || (isStale && !pagination)
  const rows = loaded?.rows ?? []
  const total = loaded?.total ?? null
  const onTotalChangeRef = useRef(onTotalChange)
  const isPaged = Boolean(pagination)
  const normalizedLabel = label.trim()
  const tableHeading = heading?.trim() || toTitleCase(normalizedLabel)
  const selectedKeySet = useMemo(
    () => new Set(selectedRowKeys),
    [selectedRowKeys],
  )

  useEffect(() => {
    onTotalChangeRef.current = onTotalChange
  }, [onTotalChange])

  useEffect(() => {
    let isCancelled = false

    const loadRows = async () => {
      try {
        const { rows: nextRows, total: nextTotal } = isPaged
          ? await requestPage<Row>(url)
          : { rows: await requestJson<Row[]>(url), total: null }

        if (!isCancelled) {
          setLoaded({ url, rows: nextRows, total: nextTotal })
          onRowsChange?.(nextRows)
          if (nextTotal !== null) {
            onTotalChangeRef.current?.(nextTotal)
          }
        }
      } catch {
        if (!isCancelled) {
          setLoaded({ url, rows: [], total: null })
          onRowsChange?.([])
          toast.error(`Unable to load ${normalizedLabel}`)
        }
      }
    }

    void loadRows()

    return () => {
      isCancelled = true
    }
  }, [isPaged, normalizedLabel, onRowsChange, refreshKey, url])

  // A page past the end (e.g. after deleting the last rows of the last page): go to the last page.
  const lastPage = pagination && total ? Math.ceil(total / pagination.pageSize) - 1 : 0
  const isPastLastPage =
    Boolean(pagination) && !isStale && rows.length === 0 && (pagination?.page ?? 0) > lastPage
  useEffect(() => {
    if (isPastLastPage) {
      pagination?.onPageChange(lastPage)
    }
  }, [isPastLastPage, lastPage, pagination])

  if (isLoading) {
    return (
      <>
        {showHeader ? <TableHeader heading={tableHeading} statusLabel="Loading" /> : null}
        {toolbar}
        <TableState title={`Loading ${normalizedLabel}`} />
      </>
    )
  }

  if (rows.length === 0 && !isPastLastPage) {
    return (
      <>
        {showHeader ? (
          <TableHeader heading={tableHeading} statusLabel={`0 ${normalizedLabel}`} />
        ) : null}
        {toolbar}
        <div
          className="grid"
          style={
            pagination
              ? { minHeight: HEADER_ROW_HEIGHT_PX + pagination.pageSize * BODY_ROW_HEIGHT_PX }
              : undefined
          }
        >
          <TableState
            title={`No ${normalizedLabel} found`}
            description={emptyDescription}
          />
        </div>
        {pagination ? (
          <TablePager pagination={pagination} total={0} label={normalizedLabel} />
        ) : null}
      </>
    )
  }

  const isRowClickable = Boolean(onRowClick)
  const isCheckable = Boolean(onCheckedRowKeysChange)
  const checkedKeySet = new Set(checkedRowKeys)
  const checkedCount = rows.filter((row) => checkedKeySet.has(getRowKey(row))).length
  const columnCount = columns.length + (isCheckable ? 1 : 0) + (actions.length > 0 ? 1 : 0)
  const fillerRowCount = pagination ? Math.max(0, pagination.pageSize - rows.length) : 0

  const toggleRow = (row: Row) => {
    const key = getRowKey(row)
    onCheckedRowKeysChange?.(
      checkedKeySet.has(key)
        ? checkedRowKeys.filter((checkedKey) => checkedKey !== key)
        : [...checkedRowKeys, key],
    )
  }

  return (
    <>
      {showHeader ? (
        <TableHeader
          heading={tableHeading}
          statusLabel={`${total ?? rows.length} ${normalizedLabel}`}
        />
      ) : null}
      {toolbar}
      <div
        className={`overflow-x-auto transition-opacity duration-150 ${isStale ? 'opacity-50' : ''}`}
        aria-busy={isStale}
      >
        <table className={`w-full border-collapse ${tableClassName}`}>
          <thead>
            <tr>
              {isCheckable ? (
                <th className={tableCheckHeaderCellClass} scope="col">
                  <SelectAllCheckbox
                    checked={checkedCount === rows.length}
                    indeterminate={checkedCount > 0 && checkedCount < rows.length}
                    label={`Select all ${normalizedLabel}`}
                    onChange={(checked) =>
                      onCheckedRowKeysChange?.(checked ? rows.map(getRowKey) : [])
                    }
                  />
                </th>
              ) : null}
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
                  bodyRowClass,
                  '[&:last-child>td]:border-b-0',
                  getRowKey(row) === selectedRowKey ||
                  selectedKeySet.has(getRowKey(row)) ||
                  checkedKeySet.has(getRowKey(row))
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
                {isCheckable ? (
                  <td className={`${tableBodyCellClass} pr-0`}>
                    <input
                      type="checkbox"
                      className={checkboxClass}
                      aria-label={rowAriaLabel?.(row) ?? `Select ${normalizedLabel}`}
                      checked={checkedKeySet.has(getRowKey(row))}
                      onChange={() => toggleRow(row)}
                      onClick={(event) => event.stopPropagation()}
                      onKeyDown={(event) => event.stopPropagation()}
                    />
                  </td>
                ) : null}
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
                    <div className="inline-flex items-center justify-end gap-1">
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
            {Array.from({ length: fillerRowCount }, (_, index) => (
              <tr key={`filler-${index}`} className={bodyRowClass} aria-hidden="true">
                <td colSpan={columnCount} className="border-b border-transparent p-0" />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pagination && total !== null ? (
        <TablePager pagination={pagination} total={total} label={normalizedLabel} />
      ) : null}
    </>
  )
}

const pagerButtonClass =
  'inline-flex h-8 min-w-8 cursor-pointer items-center justify-center rounded-[11px] border border-slate-400/15 bg-slate-400/5 px-2 text-[0.7875rem] text-[#a8b0c3] transition duration-150 hover:border-emerald-300/35 hover:text-[#f5f7fb] disabled:cursor-not-allowed disabled:opacity-40'
const pagerSelectClass =
  'h-8 cursor-pointer rounded-[11px] border border-slate-400/15 bg-[#070b12]/80 px-2 text-[0.7875rem] text-[#f5f7fb] outline-none transition duration-150 focus:border-emerald-300/40'

type TablePagerProps = {
  pagination: Pagination
  total: number
  label: string
}

function TablePager({ pagination, total, label }: TablePagerProps) {
  const { page, pageSize, onPageChange, onPageSizeChange } = pagination
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const firstRow = total === 0 ? 0 : page * pageSize + 1
  const lastRow = Math.min(total, (page + 1) * pageSize)

  return (
    <nav
      className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-400/10 px-[18px] py-[10.8px] text-[0.7875rem] text-[#a8b0c3]"
      aria-label={`Pages of ${label}`}
    >
      <select
        className={pagerSelectClass}
        aria-label="Rows per page"
        title="Rows per page"
        value={pageSize}
        onChange={(event) => onPageSizeChange(Number(event.target.value))}
      >
        {PAGE_SIZE_OPTIONS.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
      <div className="flex items-center gap-2">
        <span className="[font-variant-numeric:tabular-nums]">
          {firstRow}–{lastRow} of {total}
        </span>
        <button
          className={pagerButtonClass}
          type="button"
          onClick={() => onPageChange(0)}
          disabled={page === 0}
          aria-label="First page"
        >
          «
        </button>
        <button
          className={pagerButtonClass}
          type="button"
          onClick={() => onPageChange(page - 1)}
          disabled={page === 0}
          aria-label="Previous page"
        >
          ‹
        </button>
        <span className="[font-variant-numeric:tabular-nums]">
          Page {Math.min(page + 1, pageCount)} of {pageCount}
        </span>
        <button
          className={pagerButtonClass}
          type="button"
          onClick={() => onPageChange(page + 1)}
          disabled={page >= pageCount - 1}
          aria-label="Next page"
        >
          ›
        </button>
        <button
          className={pagerButtonClass}
          type="button"
          onClick={() => onPageChange(pageCount - 1)}
          disabled={page >= pageCount - 1}
          aria-label="Last page"
        >
          »
        </button>
      </div>
    </nav>
  )
}

type SelectAllCheckboxProps = {
  checked: boolean
  indeterminate: boolean
  label: string
  onChange: (checked: boolean) => void
}

function SelectAllCheckbox({ checked, indeterminate, label, onChange }: SelectAllCheckboxProps) {
  const ref = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (ref.current) {
      ref.current.indeterminate = indeterminate
    }
  }, [indeterminate])

  return (
    <input
      ref={ref}
      type="checkbox"
      className={checkboxClass}
      aria-label={label}
      checked={checked}
      onChange={(event) => onChange(event.target.checked)}
    />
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
