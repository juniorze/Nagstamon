import { useState } from 'react'
import { tellNumbers, tickEvery } from '../drawing.ts'
import { DataTable } from './data-table.tsx'
import { cn } from './ui.tsx'

export type Trend = { begin: string, number: number, observed: number }[]

const describe = (observed: number) => observed ? `${Math.floor(observed * 100)} % observed` : 'not observed'

/** One column for every day or hour. What nobody observed is hatched, it is not zero. */
export function TrendChart({ trend, name, unknown }: { trend: Trend, name: string, unknown: number }) {
  const [active, setActive] = useState<number | null>(null)
  const top = tellNumbers(Math.max(0, ...trend.map(({ number }) => number))), every = tickEvery(trend.length)
  const isHourly = trend[0]?.begin.includes(':'), shown = active === null ? undefined : trend[active]
  const move = (event: React.KeyboardEvent) => {
    const last = trend.length - 1, now = active ?? last
    const next = { ArrowLeft: now - 1, ArrowRight: now + 1, Home: 0, End: last }[event.key]
    if (next === undefined) return
    event.preventDefault()
    setActive(Math.min(last, Math.max(0, next)))
  }
  return <>
    <div className="solid rounded-lg px-3 pt-2 pb-1.5">
      <p aria-live="polite" className="h-5 text-right tabular-nums">{shown ? <><b className="font-semibold">{shown.number}</b> <span className="text-muted">{shown.begin}, {describe(shown.observed)}</span></>
        : <span className="text-muted">{name} per {isHourly ? 'hour' : 'day'}</span>}</p>
      <div className="flex gap-2"><div aria-hidden className="relative w-9 text-right text-[12.5px] text-muted tabular-nums">
        {[1, 0.5, 0].filter(part => Number.isInteger(top * part)).map(part => <span key={part} className="absolute right-0 -translate-y-1/2" style={{ top: `${100 - part * 100}%` }}>{top * part}</span>)}</div>
        <div role="group" tabIndex={0} aria-label={`${name}, chart with ${trend.length} columns. The arrow keys tell each of them, the table below has all.`}
          onKeyDown={move} onMouseLeave={() => setActive(null)} onBlur={() => setActive(null)} className="relative mt-2 flex h-36 min-w-0 flex-1 border-b border-control">
          {[0, 50].map(place => <span key={place} aria-hidden className="absolute inset-x-0 border-t border-line" style={{ top: `${place}%` }} />)}
          {trend.map(({ begin, number, observed }, index) => <span key={begin} onMouseEnter={() => setActive(index)}
            className={cn('relative flex min-w-0 flex-1 items-end justify-center px-px', index === active && 'bg-selected', !observed && 'hatched')}>
            {number > 0 && <span className="w-full max-w-6 rounded-t-[4px] bg-accent" style={{ height: `max(3px, ${100 * number / top}%)` }} />}</span>)}</div></div>
      <div aria-hidden className="mt-1 ml-11 flex h-5 text-[12.5px] text-muted tabular-nums">{trend.map(({ begin }, index) => <span key={begin} className="relative min-w-0 flex-1">
        {index % every === 0 && <span className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap">{isHourly ? begin.slice(11) : begin.slice(5)}</span>}</span>)}</div>
    </div>
    <p className="mt-1.5 text-muted">Hatched means not observed.{unknown > 0 && ` ${unknown} more happened while nobody observed, their ${isHourly ? 'hour' : 'day'} is not known.`}</p>
    <details className="mt-1.5"><summary className="w-fit text-accent">As a table</summary>
      <div className="mt-1.5 max-h-72 overflow-auto"><DataTable table={{ title: name, headers: [isHourly ? 'Hour' : 'Day', 'Number', 'Observed'],
        rows: trend.map(({ begin, number, observed }) => [begin, String(number), describe(observed)]) }} /></div></details></>
}
