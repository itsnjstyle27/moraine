import { Download, Search, SlidersHorizontal, X } from 'lucide-react'
import { DropdownMenu } from 'radix-ui'
import { memo } from 'react'
import { Link } from 'react-router'
import type { LakeSummary, Manifest } from '@/data/schema.gen'
import { cn } from '@/lib/cn'
import { fmtArea, fmtChange, fmtElevation, fmtNumber, lakeLabel } from '@/lib/format'
import { TIERS, type RiskTier } from '@/lib/risk'
import { Button, Skeleton, Tooltip } from '@/components/ui/primitives'
import { TierBadge, TierGlyph } from '@/components/ui/TierBadge'
import { download, isFiltered, SORT_LABELS, toCsv, type SortKey, type WatchlistFilters } from './filters'

interface WatchlistProps {
  manifest?: Manifest
  lakes?: LakeSummary[]
  filtered: LakeSummary[]
  filters: WatchlistFilters
  onFilters: (next: WatchlistFilters) => void
  selectedId?: string
  loading: boolean
}

export function Watchlist({ manifest, lakes, filtered, filters, onFilters, selectedId, loading }: WatchlistProps) {
  const tierCounts = new Map(manifest?.tiers.map((t) => [t.tier, t.lakes]))
  const toggleTier = (tier: RiskTier) =>
    onFilters({ ...filters, tiers: filters.tiers.includes(tier) ? filters.tiers.filter((t) => t !== tier) : [...filters.tiers, tier] })

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Headline numbers */}
      <div className="border-b border-line px-4 pt-4 pb-3">
        <h1 className="text-[15px] font-semibold tracking-tight">Glacial lake watchlist</h1>
        <p className="mt-0.5 text-xs text-ink-2">
          {manifest
            ? `Every lake mapped each autumn, ${manifest.region.first_year}–${manifest.region.last_year}, ranked by outburst risk.`
            : 'Loading region…'}
        </p>
        <div className="mt-3 grid grid-cols-3 gap-3">
          {manifest ? (
            <>
              <HeadlineStat label="Lakes" value={fmtNumber(manifest.stats.lakes)} />
              <HeadlineStat label="Growing" value={fmtNumber(manifest.stats.lakes_growing)} hint="significant trend" />
              <HeadlineStat label="New since start" value={fmtNumber(manifest.stats.new_lakes)} />
            </>
          ) : (
            [0, 1, 2].map((i) => <Skeleton key={i} className="h-10" />)
          )}
        </div>
      </div>

      {/* Filters */}
      <div className="space-y-2.5 border-b border-line px-4 py-3">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 h-4 w-4 -translate-y-1/2 text-muted" aria-hidden />
          <input
            type="search"
            value={filters.query}
            onChange={(e) => onFilters({ ...filters, query: e.target.value })}
            placeholder="Search by name, ID or settlement"
            aria-label="Search lakes"
            className="h-9 w-full rounded-lg border border-line bg-surface-2 pr-3 pl-8 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none"
          />
        </div>
        <fieldset className="flex flex-wrap gap-1.5">
          <legend className="sr-only">Filter by risk tier</legend>
          {TIERS.map((t) => {
            const active = filters.tiers.includes(t.tier)
            return (
              <button
                key={t.tier}
                type="button"
                aria-pressed={active}
                onClick={() => toggleTier(t.tier)}
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] font-medium transition-colors',
                  active ? 'border-accent bg-accent-soft text-ink' : 'border-line text-ink-2 hover:border-line-strong hover:text-ink',
                )}
              >
                <TierGlyph tier={t.tier} />
                {t.short}
                <span className="tabular text-muted">{tierCounts.get(t.tier) ?? 0}</span>
              </button>
            )
          })}
        </fieldset>
        <div className="flex items-center gap-2">
          <label className="sr-only" htmlFor="sort">
            Sort lakes
          </label>
          <select
            id="sort"
            value={filters.sort}
            onChange={(e) => onFilters({ ...filters, sort: e.target.value as SortKey })}
            className="h-8 min-w-0 flex-1 rounded-lg border border-line bg-surface-2 px-2 text-[13px] text-ink focus:border-accent focus:outline-none"
          >
            {(Object.keys(SORT_LABELS) as SortKey[]).map((key) => (
              <option key={key} value={key}>
                Sort: {SORT_LABELS[key]}
              </option>
            ))}
          </select>
          <DropdownMenu.Root>
            <DropdownMenu.Trigger asChild>
              <Button
                size="sm"
                variant={filters.growingOnly || filters.glacierContactOnly ? 'outline' : 'secondary'}
                aria-label="More filters"
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Filters
              </Button>
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content
                align="end"
                sideOffset={6}
                className="z-50 min-w-56 rounded-xl border border-line bg-surface p-1.5 text-sm shadow-panel"
              >
                <DropdownMenu.CheckboxItem
                  checked={filters.growingOnly}
                  onCheckedChange={(v) => onFilters({ ...filters, growingOnly: v === true })}
                  className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 outline-none data-[highlighted]:bg-surface-2"
                >
                  <CheckBox checked={filters.growingOnly} /> Significantly growing only
                </DropdownMenu.CheckboxItem>
                <DropdownMenu.CheckboxItem
                  checked={filters.glacierContactOnly}
                  onCheckedChange={(v) => onFilters({ ...filters, glacierContactOnly: v === true })}
                  className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 outline-none data-[highlighted]:bg-surface-2"
                >
                  <CheckBox checked={filters.glacierContactOnly} /> In contact with a glacier
                </DropdownMenu.CheckboxItem>
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
          <Tooltip content="Download this list as CSV">
            <Button
              size="sm"
              variant="ghost"
              aria-label="Download CSV"
              disabled={!filtered.length}
              onClick={() => download('moraine-watchlist.csv', toCsv(filtered), 'text/csv')}
            >
              <Download className="h-3.5 w-3.5" />
            </Button>
          </Tooltip>
        </div>
        {isFiltered(filters) && lakes ? (
          <div className="flex items-center justify-between text-xs text-ink-2">
            <span>
              Showing {fmtNumber(filtered.length)} of {fmtNumber(lakes.length)} lakes
            </span>
            <button
              type="button"
              className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
              onClick={() => onFilters({ ...filters, query: '', tiers: [], growingOnly: false, glacierContactOnly: false })}
            >
              <X className="h-3 w-3" /> Clear
            </button>
          </div>
        ) : null}
      </div>

      {/* List */}
      <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto" aria-busy={loading}>
        {loading ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 8 }, (_, i) => (
              <Skeleton key={i} className="h-14" />
            ))}
          </div>
        ) : filtered.length === 0 ? (
          <p className="px-4 py-10 text-center text-sm text-ink-2">No lakes match these filters.</p>
        ) : (
          <ol className="divide-y divide-line" aria-label="Lakes">
            {filtered.map((lake) => (
              <WatchlistRow key={lake.id} lake={lake} selected={lake.id === selectedId} />
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}

function HeadlineStat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-surface-2 px-2.5 py-2">
      <div className="text-lg leading-none font-semibold">{value}</div>
      <div className="mt-1 truncate text-[11px] text-muted" title={hint}>
        {label}
      </div>
    </div>
  )
}

function CheckBox({ checked }: { checked: boolean }) {
  return (
    <span
      aria-hidden
      className={cn(
        'flex h-4 w-4 items-center justify-center rounded border text-[10px]',
        checked ? 'border-accent bg-accent text-accent-ink' : 'border-line-strong',
      )}
    >
      {checked ? '✓' : ''}
    </span>
  )
}

const WatchlistRow = memo(function WatchlistRow({ lake, selected }: { lake: LakeSummary; selected: boolean }) {
  const growing = lake.trend_significant && (lake.trend_km2_per_decade ?? 0) > 0
  return (
    <li style={{ contentVisibility: 'auto', containIntrinsicSize: '0 64px' }}>
      <Link
        to={`/lakes/${lake.id}`}
        aria-current={selected ? 'page' : undefined}
        className={cn(
          'flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-surface-2',
          selected && 'bg-accent-soft hover:bg-accent-soft',
        )}
      >
        <span className="tabular w-7 shrink-0 text-right text-xs text-muted">{lake.risk_rank}</span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-[13px] font-medium">{lakeLabel(lake)}</span>
          </div>
          <div className="tabular mt-0.5 truncate text-xs text-ink-2">
            {fmtArea(lake.area_km2)}
            <span aria-hidden className="mx-1.5 text-line-strong">
              ·
            </span>
            <span className={cn(growing && 'font-medium text-ink')}>{fmtChange(lake)}</span>
            {lake.first_year ? ` since ${lake.first_year}` : ''}
            <span aria-hidden className="mx-1.5 text-line-strong">
              ·
            </span>
            {fmtElevation(lake.elevation_m)}
          </div>
        </div>
        <TierBadge tier={lake.tier} compact />
      </Link>
    </li>
  )
})
