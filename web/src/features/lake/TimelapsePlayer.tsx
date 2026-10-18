import { Columns2, Pause, Play, SkipBack, SkipForward } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { dataUrl } from '@/data/api'
import type { Frame } from '@/data/schema.gen'
import { cn } from '@/lib/cn'
import { fmtArea } from '@/lib/format'
import { Button, Tooltip } from '@/components/ui/primitives'

const FRAME_MS = 700

interface Props {
  frames: Frame[]
  aspect: number
  /** Year shown, controlled by the parent so the area chart can follow along. */
  year?: number
  onYear?: (year: number) => void
  className?: string
}

function frameLabel(frame: Frame): string {
  return frame.label ?? String(frame.year)
}

function viewBox(aspect: number): [number, number] {
  return aspect >= 1 ? [1000, 1000 / aspect] : [1000 * aspect, 1000]
}

/** Year-by-year satellite frames of one lake with its outline, play/scrub controls and a
 * before/after swipe between any two years. */
export function TimelapsePlayer({ frames, aspect, year, onYear, className }: Props) {
  const [localIndex, setLocalIndex] = useState(() => Math.max(0, frames.length - 1))
  const [playing, setPlaying] = useState(false)
  const [compare, setCompare] = useState(false)
  const [baseIndex, setBaseIndex] = useState(0)
  const [swipe, setSwipe] = useState(50)
  const [showOutline, setShowOutline] = useState(true)

  // A year chosen elsewhere (e.g. on the area chart) wins when it has a frame.
  const controlled = year != null ? frames.findIndex((f) => f.year === year) : -1
  const index = controlled >= 0 ? controlled : localIndex

  const go = useCallback(
    (i: number) => {
      const next = (i + frames.length) % frames.length
      setLocalIndex(next)
      const f = frames[next]
      if (f) onYear?.(f.year)
    },
    [frames, onYear],
  )

  useEffect(() => {
    if (!playing) return
    const id = window.setInterval(() => go(index + 1), FRAME_MS)
    return () => window.clearInterval(id)
  }, [playing, index, go])

  // Warm the browser cache so playback does not stutter.
  useEffect(() => {
    for (const f of frames) {
      const img = new Image()
      img.src = dataUrl(f.url)
    }
  }, [frames])

  const [w, h] = useMemo(() => viewBox(aspect), [aspect])
  const frame = frames[index]
  const base = frames[baseIndex]
  if (!frame) return null

  return (
    <figure className={cn('space-y-2', className)} aria-label={`Satellite time-lapse of the lake, showing ${frameLabel(frame)}`}>
      <div className="relative overflow-hidden rounded-lg border border-line bg-black" style={{ aspectRatio: `${w} / ${h}` }}>
        <img src={dataUrl(frame.url)} alt="" className="absolute inset-0 h-full w-full object-cover" draggable={false} />
        {compare && base ? (
          <div className="absolute inset-0 overflow-hidden" style={{ clipPath: `inset(0 ${100 - swipe}% 0 0)` }}>
            <img src={dataUrl(base.url)} alt="" className="absolute inset-0 h-full w-full object-cover" draggable={false} />
          </div>
        ) : null}
        {showOutline ? (
          <svg viewBox={`0 0 ${w} ${h}`} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
            {compare && base?.outline_path ? (
              <path
                d={base.outline_path}
                fill="none"
                stroke="#ffd166"
                strokeWidth={3}
                strokeDasharray="10 7"
                vectorEffect="non-scaling-stroke"
              />
            ) : null}
            {frame.outline_path ? (
              <path d={frame.outline_path} fill="none" stroke="#7cf3ff" strokeWidth={2} vectorEffect="non-scaling-stroke" />
            ) : null}
          </svg>
        ) : null}
        {compare ? (
          <>
            <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-white shadow" style={{ left: `${swipe}%` }} />
            <input
              type="range"
              min={0}
              max={100}
              value={swipe}
              onChange={(e) => setSwipe(Number(e.target.value))}
              aria-label="Before and after divider"
              className="absolute inset-0 h-full w-full cursor-ew-resize opacity-0"
            />
            <span className="absolute top-2 left-2 rounded bg-black/65 px-1.5 py-0.5 text-[11px] font-semibold text-[#ffd166]">
              {base ? frameLabel(base) : null}
            </span>
          </>
        ) : null}
        <div className="pointer-events-none absolute right-2 bottom-2 rounded-md bg-black/65 px-2 py-1 text-right text-white">
          <div className="text-lg leading-none font-semibold tabular">{frameLabel(frame)}</div>
          <div className="mt-0.5 text-[11px] text-white/80 tabular">
            {frame.area_km2 != null ? fmtArea(frame.area_km2) : 'area n/a'} · {frame.sensor === 'landsat' ? 'Landsat' : 'Sentinel-2'}
            {frame.quality !== 'good' ? ' · partial' : ''}
          </div>
        </div>
      </div>

      <div className="flex items-center gap-1.5">
        <Button size="icon" variant="ghost" aria-label="Previous year" onClick={() => go(index - 1)}>
          <SkipBack className="h-4 w-4" />
        </Button>
        <Button size="icon" variant="secondary" aria-label={playing ? 'Pause' : 'Play'} onClick={() => setPlaying((p) => !p)}>
          {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
        </Button>
        <Button size="icon" variant="ghost" aria-label="Next year" onClick={() => go(index + 1)}>
          <SkipForward className="h-4 w-4" />
        </Button>
        <input
          type="range"
          min={0}
          max={frames.length - 1}
          value={index}
          onChange={(e) => go(Number(e.target.value))}
          aria-label="Year"
          aria-valuetext={frameLabel(frame)}
          className="mx-1 h-1.5 min-w-0 flex-1 cursor-pointer accent-[var(--c-accent)]"
        />
        <Tooltip content={compare ? 'Exit before/after' : 'Compare two years side by side'}>
          <Button
            size="icon"
            variant={compare ? 'outline' : 'ghost'}
            aria-pressed={compare}
            aria-label="Before and after"
            onClick={() => {
              setCompare((c) => !c)
              setPlaying(false)
            }}
          >
            <Columns2 className="h-4 w-4" />
          </Button>
        </Tooltip>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
        {compare ? (
          <label className="flex items-center gap-2">
            Compare with
            <select
              value={baseIndex}
              onChange={(e) => setBaseIndex(Number(e.target.value))}
              className="h-7 rounded-md border border-line bg-surface-2 px-1.5 text-xs text-ink"
            >
              {frames.map((f, i) => (
                <option key={f.url} value={i}>
                  {frameLabel(f)}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span>
            {frames[0]?.year}–{frames[frames.length - 1]?.year} · {frames.length} cloud-free years
          </span>
        )}
        <label className="flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={showOutline}
            onChange={(e) => setShowOutline(e.target.checked)}
            className="accent-[var(--c-accent)]"
          />
          Outline
        </label>
      </div>
    </figure>
  )
}
