import { useEffect, useRef, type KeyboardEvent } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { ROW_HEIGHTS, type Density } from '../density.ts'
import { getSeverity, type Severity } from '../severity.ts'
import { StateMessage, StatusBadge } from './status.tsx'
import { cn } from './ui.tsx'

export type Alert = {
  id: string
  status: string
  priority: string
  host: string
  service: string
  info: string
  duration: string
  responsible: string
  monitor: string
  handled: boolean
  fresh?: boolean
}

const COLUMNS = ['Status', 'Prio', 'Host', 'Service', 'Information', 'Duration', 'Responsible', 'Monitor']
const GRID = 'grid grid-cols-[108px_32px_minmax(120px,1fr)_minmax(90px,.9fr)_minmax(120px,2.1fr)_60px_88px_80px] items-center gap-3 px-3.5'
const EDGES: Record<Severity, string> = {
  critical: 'border-l-critical', high: 'border-l-high', warning: 'border-l-warning', unknown: 'border-l-unknown',
  information: 'border-l-information', ok: 'border-l-ok',
}

type Props = { alerts: Alert[], active: string | null, onActivate: (id: string) => void, density: Density }

/** One line per alert. Only the lines on the screen exist, so ten thousand alerts are as quick as ten. */
export function AlertTable({ alerts, active, onActivate, density }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const height = ROW_HEIGHTS[density]
  const rows = useVirtualizer({
    count: alerts.length,
    getScrollElement: () => box.current,
    estimateSize: () => height,
    getItemKey: index => alerts[index]!.id,
    overscan: 8,
    // the head covers the first line otherwise
    scrollPaddingStart: 30,
  })
  useEffect(() => rows.measure(), [rows, height])
  const at = alerts.findIndex(alert => alert.id === active)

  function move(event: KeyboardEvent) {
    const page = Math.max(1, Math.floor((box.current?.clientHeight ?? 0) / height) - 2)
    const steps: Record<string, number> = {
      ArrowDown: at + 1, ArrowUp: at - 1, PageDown: at + page, PageUp: at - page, Home: 0, End: alerts.length - 1,
    }
    const wanted = steps[event.key]
    if (wanted === undefined || !alerts.length) return
    event.preventDefault()
    const next = Math.min(alerts.length - 1, Math.max(0, wanted))
    onActivate(alerts[next]!.id)
    rows.scrollToIndex(next)
  }

  const visible = rows.getVirtualItems()
  return <div ref={box} role="grid" tabIndex={0} aria-label="Alerts" aria-rowcount={alerts.length + 1} aria-colcount={COLUMNS.length}
    aria-activedescendant={visible.some(row => row.index === at) ? `alert-${at}` : undefined} onKeyDown={move}
    className="min-h-0 flex-1 overflow-auto -outline-offset-2">
    <div role="row" aria-rowindex={1} className={cn(GRID, 'sticky top-0 z-10 h-[30px] min-w-[860px] border-b border-line bg-raised text-[12.5px] text-muted')}>
      {COLUMNS.map(name => <span key={name} role="columnheader" className="truncate">{name}</span>)}
    </div>
    {!alerts.length && <StateMessage kind="empty" title="No alerts here">Nothing fits to the search and the filters.</StateMessage>}
    <div role="rowgroup" className="relative min-w-[860px]" style={{ height: rows.getTotalSize() }}>
      {visible.map(row => {
        const alert = alerts[row.index]!
        return <div key={row.key} id={`alert-${row.index}`} role="row" aria-rowindex={row.index + 2} aria-selected={row.index === at}
          onClick={() => onActivate(alert.id)} style={{ height: row.size, transform: `translateY(${row.start}px)` }}
          className={cn(GRID, 'absolute inset-x-0 top-0 cursor-pointer border-b border-l-3 border-b-line text-[length:var(--row-text)]',
            row.index === at ? 'bg-selected' : 'hover:bg-raised',
            alert.handled ? 'border-l-transparent text-muted' : EDGES[getSeverity(alert.status)])}>
          <span role="gridcell" className="flex min-w-0"><StatusBadge status={alert.status} handled={alert.handled} /></span>
          <span role="gridcell" className="tabular-nums">{alert.priority}</span>
          <span role="gridcell" title={alert.host} className="flex min-w-0 items-center gap-2">
            <b className="truncate font-semibold">{alert.host}</b>
            {alert.fresh && <span className="rounded border border-accent px-1 text-[11.5px] leading-4 text-accent">New</span>}
          </span>
          <span role="gridcell" title={alert.service} className="truncate">{alert.service || 'Host'}</span>
          <span role="gridcell" title={alert.info} className="truncate text-muted">{alert.info}</span>
          <span role="gridcell" className="truncate tabular-nums">{alert.duration}</span>
          <span role="gridcell" title={alert.responsible} className="truncate text-muted">
            {alert.handled ? 'Acknowledged' : alert.responsible || '-'}</span>
          <span role="gridcell" title={alert.monitor} className="truncate text-muted">{alert.monitor}</span>
        </div>
      })}
    </div>
  </div>
}
