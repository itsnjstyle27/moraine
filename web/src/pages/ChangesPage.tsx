import { Droplets, Sparkles, TrendingUp, Zap } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useChanges } from '@/data/api'
import type { ChangeEvent } from '@/data/schema.gen'
import { fmtNumber } from '@/lib/format'
import { Notice, Segmented, Skeleton } from '@/components/ui/primitives'
import { TierBadge } from '@/components/ui/TierBadge'

type Kind = ChangeEvent['kind']

const KINDS: Record<Kind, { label: string; icon: typeof Sparkles }> = {
  new_lake: { label: 'New lake', icon: Sparkles },
  rapid_growth: { label: 'Rapid growth', icon: TrendingUp },
  accelerating: { label: 'Accelerating', icon: Zap },
  drainage: { label: 'Drainage', icon: Droplets },
}

export default function ChangesPage() {
  const { data, isLoading, error } = useChanges()
  const [kind, setKind] = useState<'all' | Kind>('all')

  const byYear = useMemo(() => {
    const events = (data?.events ?? []).filter((e) => kind === 'all' || e.kind === kind)
    const groups = new Map<number, ChangeEvent[]>()
    for (const e of events) groups.set(e.year, [...(groups.get(e.year) ?? []), e])
    return [...groups.entries()].sort((a, b) => b[0] - a[0])
  }, [data, kind])

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl px-4 pt-8 pb-16 sm:px-6">
        <h1 className="text-2xl font-semibold tracking-tight">What changed</h1>
        <p className="mt-2 text-sm leading-relaxed text-ink-2">
          Notable changes found in the yearly lake maps: lakes that formed, lakes growing faster than 30% per decade, growth that sped up,
          and sudden losses of area that can mark an outburst or drainage.
        </p>
        <Segmented
          label="Filter changes"
          value={kind}
          onChange={setKind}
          className="mt-5"
          options={[{ value: 'all', label: 'All' }, ...(Object.keys(KINDS) as Kind[]).map((k) => ({ value: k, label: KINDS[k].label }))]}
        />

        {isLoading ? (
          <div className="mt-6 space-y-3">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : error || !data ? (
          <Notice title="No change feed yet">
            Run <code className="font-mono">moraine export</code> to generate it.
          </Notice>
        ) : byYear.length === 0 ? (
          <p className="mt-8 text-sm text-ink-2">No changes of this kind.</p>
        ) : (
          <div className="mt-6 space-y-8">
            {byYear.map(([year, events]) => (
              <section key={year} aria-labelledby={`y${year}`}>
                <h2
                  id={`y${year}`}
                  className="tabular sticky top-0 z-10 -mx-1 bg-page/95 px-1 py-1 text-sm font-semibold text-ink-2 backdrop-blur"
                >
                  {year}
                </h2>
                <ul className="mt-2 divide-y divide-line rounded-xl border border-line bg-surface">
                  {events.map((e) => {
                    const meta = KINDS[e.kind]
                    const Icon = meta.icon
                    return (
                      <li key={`${e.lake_id}-${e.kind}-${e.year}`}>
                        <Link to={`/lakes/${e.lake_id}`} className="flex items-start gap-3 px-4 py-3 hover:bg-surface-2">
                          <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">
                            <Icon className="h-4 w-4" aria-hidden />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                              <span className="text-sm font-medium">{e.lake_name ?? e.lake_id}</span>
                              <span className="text-xs text-muted">{meta.label}</span>
                            </span>
                            <span className="mt-0.5 block text-[13px] text-ink-2">{e.description}</span>
                          </span>
                          <span className="flex shrink-0 flex-col items-end gap-1">
                            <span className="tabular text-sm font-semibold">
                              {fmtNumber(e.magnitude, e.magnitude < 1 ? 3 : 0)}
                              <span className="ml-1 text-xs font-normal text-muted">{e.unit}</span>
                            </span>
                            <TierBadge tier={e.tier} compact />
                          </span>
                        </Link>
                      </li>
                    )
                  })}
                </ul>
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
