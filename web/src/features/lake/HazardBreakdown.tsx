import { Info } from 'lucide-react'
import type { HazardFactor, LakeSummary } from '@/data/schema.gen'
import { fmtNumber } from '@/lib/format'
import { Tooltip } from '@/components/ui/primitives'

function factorValue(f: HazardFactor): string {
  if (f.value == null) return f.key === 'glacier_contact' ? 'no ice nearby' : '–'
  switch (f.key) {
    case 'volume':
      return `${fmtNumber(f.value, f.value < 1 ? 2 : 1)} million m³`
    case 'growth':
      return `${f.value >= 0 ? '+' : '−'}${fmtNumber(Math.abs(f.value), 0)}% per decade`
    case 'glacier_contact':
      return f.value <= 60 ? 'touching' : `${fmtNumber(f.value, 0)} m away`
    case 'trigger_slopes':
      return `${fmtNumber(f.value, 0)}% of surroundings`
    case 'outlet_gradient':
      return `${fmtNumber(f.value, 0)} m per km`
    case 'upstream_lakes':
      return f.value > 0 ? `${fmtNumber(f.value, 1)} million m³` : 'none'
    default:
      return `${fmtNumber(f.value, 1)} ${f.unit}`
  }
}

function ScoreBar({ score, label }: { score: number; label: string }) {
  return (
    <div
      className="h-2 w-full overflow-hidden rounded-full bg-surface-3"
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={1}
      aria-valuenow={Number(score.toFixed(2))}
    >
      <div className="h-full rounded-full bg-series-1" style={{ width: `${Math.max(2, score * 100)}%` }} />
    </div>
  )
}

/** How the hazard score is built: each factor's raw value, its 0-1 score, weight and
 * regional percentile. The bars are one series (score), so no legend is needed. */
export function HazardBreakdown({ factors, summary }: { factors: HazardFactor[]; summary: LakeSummary }) {
  const sorted = [...factors].sort((a, b) => b.contribution - a.contribution)
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-2">
        <ScoreTile label="Hazard" value={summary.hazard_score} hint="likelihood × size" />
        <ScoreTile label="Exposure" value={summary.exposure_score} hint="what is downstream" />
        <ScoreTile label="Risk" value={summary.risk_score} hint={`rank ${summary.risk_rank}`} />
      </div>
      <ul className="space-y-3">
        {sorted.map((f) => (
          <li key={f.key}>
            <div className="mb-1 flex items-baseline justify-between gap-2 text-[13px]">
              <span className="flex items-center gap-1.5 font-medium">
                {f.label}
                <Tooltip content={f.explanation}>
                  <button type="button" className="text-muted hover:text-ink" aria-label={`About ${f.label}`}>
                    <Info className="h-3.5 w-3.5" />
                  </button>
                </Tooltip>
              </span>
              <span className="tabular text-xs text-ink-2">{factorValue(f)}</span>
            </div>
            <ScoreBar score={f.score} label={`${f.label} score`} />
            <div className="tabular mt-1 flex justify-between text-[11px] text-muted">
              <span>
                score {f.score.toFixed(2)} × weight {f.weight.toFixed(2)} = {f.contribution.toFixed(3)}
              </span>
              <span>higher than {fmtNumber(f.percentile, 0)}% of lakes</span>
            </div>
          </li>
        ))}
      </ul>
      <p className="text-xs leading-relaxed text-ink-2">
        The hazard score is the weighted sum of the factor scores. Risk is the geometric mean of hazard and exposure; the tier comes from a
        risk matrix, so a lake needs both an elevated hazard and exposed assets downstream to reach the top tier.
      </p>
    </div>
  )
}

function ScoreTile({ label, value, hint }: { label: string; value: number; hint: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface-2 px-2.5 py-2">
      <div className="text-[11px] text-muted">{label}</div>
      <div className="tabular text-lg leading-tight font-semibold">{value.toFixed(2)}</div>
      <div className="truncate text-[11px] text-ink-2">{hint}</div>
    </div>
  )
}
