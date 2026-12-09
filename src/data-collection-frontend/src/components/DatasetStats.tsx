import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { getDatasetStats } from '../actions'
import type { ClassClipCount, DatasetStats as Stats } from '../actions'
import { panelClass, panelLabelClass } from '../ui/classes'
import { formatBytes } from './sizeColumn'

type ClassOrder = 'fewest' | 'most' | 'name'

const classOrders: Record<ClassOrder, { label: string; compare: (a: ClassClipCount, b: ClassClipCount) => number }> = {
  fewest: { label: 'Fewest clips first', compare: (a, b) => a.clips_count - b.clips_count || a.name.localeCompare(b.name) },
  most: { label: 'Most clips first', compare: (a, b) => b.clips_count - a.clips_count || a.name.localeCompare(b.name) },
  name: { label: 'Name', compare: (a, b) => a.name.localeCompare(b.name) },
}

const subtleButtonClass =
  'cursor-pointer text-xs text-[#738099]/70 transition hover:text-[#a8b0c3] focus-visible:text-[#a8b0c3]'

type StatCardProps = {
  label: string
  value: number | string | undefined
  title?: string
}

function StatCard({ label, value, title }: StatCardProps) {
  return (
    <div className="rounded-[14px] border border-slate-400/10 bg-[#070b12]/60 px-3.5 py-2.5" title={title}>
      <p className="m-0 text-xs text-[#738099]">{label}</p>
      <p className="m-0 text-xl font-semibold text-[#f5f7fb] [font-variant-numeric:tabular-nums]">
        {value ?? '…'}
      </p>
    </div>
  )
}

type DatasetStatsProps = {
  datasetId: number
  // Changes whenever the dataset's videos may have changed.
  refreshKey: number
}

export default function DatasetStats({ datasetId, refreshKey }: DatasetStatsProps) {
  const [stats, setStats] = useState<Stats | null>(null)
  const [areOptionsShown, setAreOptionsShown] = useState(false)
  const [order, setOrder] = useState<ClassOrder>('fewest')

  useEffect(() => {
    let isCurrent = true
    getDatasetStats(datasetId)
      .then((nextStats) => {
        if (isCurrent) {
          setStats(nextStats)
        }
      })
      .catch(() => {
        if (isCurrent) {
          toast.error('Unable to load dataset statistics')
        }
      })
    return () => {
      isCurrent = false
    }
  }, [datasetId, refreshKey])

  const classes = useMemo(
    () => [...(stats?.classes ?? [])].sort(classOrders[order].compare),
    [stats, order],
  )
  const maxClips = Math.max(1, ...classes.map((item) => item.clips_count))

  let size: string | undefined
  let sizeTitle: string | undefined
  if (stats) {
    size = stats.size_bytes == null ? '—' : formatBytes(stats.size_bytes)
    if (stats.unmeasured_videos_count > 0) {
      sizeTitle = `${stats.unmeasured_videos_count} of ${stats.videos_count} videos not measured yet. Recompute the landmarks to measure them.`
      size = stats.size_bytes == null ? size : `≥ ${size}`
    }
  }

  return (
    <section className={`${panelClass} p-5`} aria-label="Dataset statistics">
      <p className={`${panelLabelClass} mb-3`}>Statistics</p>
      {/* Fixed height: the class list fills the height of the cards and scrolls inside. */}
      <div className="grid gap-2.5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        {/* Two rows: Size, Videos and Clips; then Classes and Videos without clips. */}
        <div className="grid grid-cols-6 gap-2.5">
          <div className="col-span-2">
            <StatCard label="Size" value={size} title={sizeTitle} />
          </div>
          <div className="col-span-2">
            <StatCard label="Videos" value={stats?.videos_count} />
          </div>
          <div className="col-span-2">
            <StatCard label="Clips" value={stats?.clips_count} />
          </div>
          <div className="col-span-3">
            <StatCard label="Classes" value={stats?.classes.length} />
          </div>
          <div className="col-span-3">
            <StatCard label="Videos without clips" value={stats?.videos_without_clips_count} />
          </div>
        </div>

        <div className="relative h-60 rounded-[14px] border border-slate-400/10 bg-[#070b12]/60 lg:h-auto">
          <div className="absolute inset-0 flex flex-col px-3.5 py-2.5">
            <div className="mb-2 flex min-h-[26px] items-center gap-4">
              <p className="m-0 text-xs text-[#738099]">Clips per class</p>
              <button
                type="button"
                className={`${subtleButtonClass} ml-auto`}
                aria-expanded={areOptionsShown}
                onClick={() => setAreOptionsShown((isShown) => !isShown)}
              >
                Options
              </button>
              {areOptionsShown ? (
                <select
                  aria-label="Class order"
                  className="cursor-pointer rounded-lg border border-slate-400/15 bg-[#070b12]/80 px-2 py-1 text-xs text-[#a8b0c3] outline-none focus:border-emerald-300/40"
                  value={order}
                  onChange={(event) => setOrder(event.target.value as ClassOrder)}
                >
                  {Object.entries(classOrders).map(([value, { label }]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              ) : null}
            </div>
            {stats && classes.length === 0 ? (
              <p className="m-0 text-sm text-[#738099]">No clips yet.</p>
            ) : (
              <ul className="m-0 grid min-h-0 flex-1 list-none content-start gap-1.5 overflow-y-auto p-0 pr-2">
                {classes.map((item) => (
                  <li
                    key={item.id}
                    className="grid grid-cols-[minmax(0,160px)_minmax(0,1fr)_3rem] items-center gap-3 text-sm"
                  >
                    <span className="truncate text-[#a8b0c3]" title={item.name}>
                      {item.name}
                    </span>
                    <span className="h-2 rounded bg-slate-400/10">
                      <span
                        className="block h-2 rounded bg-emerald-400/70"
                        style={{ width: `${(item.clips_count / maxClips) * 100}%` }}
                      />
                    </span>
                    <span className="text-right text-[#f5f7fb] [font-variant-numeric:tabular-nums]">
                      {item.clips_count}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
