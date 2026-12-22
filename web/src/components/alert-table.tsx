import { useEffect, useLayoutEffect, useRef, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight } from 'lucide-react'
import { ROW_HEIGHTS, type Density } from '../density.ts'
import { getAge, getKey, getName, isSortable, type Alert, type Item, type Sorting } from '../model.ts'
import { getSeverity, type Severity } from '../severity.ts'
import { StatusBadge } from './status.tsx'
import { cn } from './ui.tsx'

type Column = { name: string, width: number, share?: number, text: (alert: Alert) => string }
export const COLUMNS: Record<string, Column> = {
  status: { name: 'Status', width: 112, text: alert => alert.status },
  priority: { name: 'Prio', width: 34, text: alert => `P${alert.priority}` },
  host: { name: 'Host', width: 130, share: 1, text: alert => alert.host },
  service: { name: 'Service', width: 90, share: 0.9, text: alert => alert.service || 'Host' },
  info: { name: 'Information', width: 140, share: 2.1, text: alert => alert.info },
  duration: { name: 'Duration', width: 72, text: alert => getAge(alert.seconds) || alert.duration },
  responsible: { name: 'Responsible', width: 84, text: alert => alert.responsible || '-' },
  stage: { name: 'Stage', width: 92, text: alert => alert.stage },
  sla: { name: 'SLA', width: 100, text: alert => alert.sla },
  tickets: { name: 'Tickets', width: 96, text: alert => alert.tickets.join(', ') },
  last_check: { name: 'Last check', width: 140, text: alert => alert.last_check },
  attempt: { name: 'Attempt', width: 66, text: alert => alert.attempt },
  comment: { name: 'Comment', width: 120, share: 1, text: alert => alert.comment },
  monitor: { name: 'Monitor', width: 80, text: alert => alert.monitor },
}
/** Without them nobody knows what a line is about. */
export const FIXED = ['status', 'host']
export const DEFAULT_COLUMNS = ['status', 'priority', 'host', 'service', 'info', 'duration', 'responsible', 'monitor']

const HEAD = 30, GAP = 12, PADDING = 28, BOX = 18
const EDGES: Record<Severity, string> = {
  critical: 'border-l-critical', high: 'border-l-high', warning: 'border-l-warning', unknown: 'border-l-unknown',
  information: 'border-l-information', ok: 'border-l-ok',
}
const getRowKey = (item: Item) => item.kind === 'group' ? `group ${item.key}` : item.key

type Props = {
  items: Item[], open: ReadonlyMap<string, Alert>, news: ReadonlyMap<string, string>, stages: ReadonlyMap<string, string>,
  columns: string[], density: Density, sorting: Sorting,
  /** Without it the order is the one of Nagstamon. */
  onSort?: (sorting: Sorting) => void, onFold: (key: string) => void,
  active: string | null, onActivate: (key: string, alert?: Alert) => void, selected: ReadonlySet<string>, onSelect: (keys: string[], on: boolean) => void,
  /** The user does something in the table, so nothing should move. */
  onUse: () => void, onEnter: () => void,
  /** What was asked for: another question begins at the top. */
  question: string, reveal: { key: string } | null, children?: ReactNode,
}

/** One line per alert. Only the lines on the screen exist, so ten thousand alerts are as quick as ten. */
export function AlertTable({ items, open, news, stages, columns, density, sorting, onSort, onFold, active, onActivate, selected, onSelect, onUse, onEnter,
  question, reveal, children }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const last = useRef({ items, question, height: 0 })
  const anchor = useRef<string | null>(null)
  const height = ROW_HEIGHTS[density]
  const rows = useVirtualizer({
    count: items.length, getScrollElement: () => box.current, estimateSize: () => height, getItemKey: index => getRowKey(items[index]!), overscan: 8,
    // the head covers the first line otherwise
    scrollPaddingStart: HEAD,
  })
  useEffect(() => rows.measure(), [rows, height])

  // whoever has scrolled down keeps reading the same lines when others come or go above them
  useLayoutEffect(() => {
    const before = last.current, element = box.current!
    last.current = { items, question, height }
    if (before.question !== question) element.scrollTop = 0
    else if (before.items !== items && element.scrollTop > 0 && before.height) {
      const first = Math.floor(element.scrollTop / before.height), places = new Map(items.map((item, index) => [getRowKey(item), index]))
      const kept = before.items.findIndex((item, index) => index >= first && places.has(getRowKey(item)))
      if (kept >= 0) element.scrollTop += places.get(getRowKey(before.items[kept]!))! * height - kept * before.height
    }
  }, [items, question, height])

  const at = items.findIndex(item => getRowKey(item) === active)
  useEffect(() => {
    const index = reveal ? items.findIndex(item => item.key === reveal.key) : -1
    if (index >= 0) rows.scrollToIndex(index, { align: 'center' })
    // only when somebody asks for it, not with every new answer
    // eslint-disable-next-line
  }, [reveal])

  const listed = items.filter(item => item.kind === 'alert' && open.has(item.key)).map(item => item.key)
  const chosen = listed.filter(key => selected.has(key)).length

  function activate(index: number) {
    const item = items[index]!
    onActivate(getRowKey(item), item.kind === 'alert' ? item.alert : undefined)
  }

  function toggle(index: number, range = false) {
    const item = items[index]!
    const keysOf = (one: Item) => (one.kind === 'group' ? one.alerts.map(getKey) : [one.key])
      .filter(key => open.has(key))
    const from = range ? items.findIndex(one => getRowKey(one) === anchor.current) : -1
    const keys = from < 0 ? keysOf(item) : items.slice(Math.min(from, index), Math.max(from, index) + 1).filter(one => one.kind === 'alert').flatMap(keysOf)
    anchor.current = getRowKey(item)
    onSelect(keys, from >= 0 || !keys.every(key => selected.has(key)))
  }

  function press(event: KeyboardEvent) {
    // the buttons and boxes inside have their own keys
    if (event.target !== box.current || !items.length) return
    onUse()
    const page = Math.max(1, Math.floor((box.current!.clientHeight - HEAD) / height) - 1), item = items[at]
    const steps: Record<string, number> = {
      ArrowDown: at + 1, ArrowUp: at - 1, PageDown: at + page, PageUp: at - page, Home: 0, End: items.length - 1,
    }
    const wanted = steps[event.key]
    if (wanted !== undefined) {
      const next = Math.min(items.length - 1, Math.max(0, wanted))
      activate(next)
      rows.scrollToIndex(next)
    } else if (event.key === ' ' && item) toggle(at, event.shiftKey)
    else if (event.key === 'a' && (event.ctrlKey || event.metaKey)) onSelect(listed, true)
    else if (item?.kind === 'group' && (event.key === 'Enter' || event.key === (item.open ? 'ArrowLeft' : 'ArrowRight'))) onFold(item.key)
    else if (event.key === 'Enter' && item) onEnter()
    else return
    event.preventDefault()
  }

  function click(event: MouseEvent, index: number) {
    onUse()
    if (event.shiftKey || event.ctrlKey || event.metaKey) toggle(index, event.shiftKey)
    // text may be marked to copy it
    else if (!getSelection()?.toString()) activate(index)
  }

  const shown = columns.map(id => [id, COLUMNS[id]!] as const)
  const grid = { gridTemplateColumns: [`${BOX}px`, ...shown.map(([, { width, share }]) => share ? `minmax(${width}px,${share}fr)` : `${width}px`)].join(' ') }
  const width = { minWidth: BOX + PADDING + shown.reduce((sum, [, column]) => sum + column.width + GAP, 0) }
  const visible = rows.getVirtualItems()
  return <div ref={box} role="grid" tabIndex={0} aria-label="Alerts" aria-multiselectable aria-rowcount={items.length + 1} aria-colcount={shown.length + 1}
    aria-activedescendant={visible.some(row => row.index === at) ? `alert-${at}` : undefined} onKeyDown={press} onPointerMove={onUse} onWheel={onUse}
    className="min-h-0 flex-1 overflow-auto -outline-offset-2 small:h-[max(200px,60vh)] small:flex-none">
    <div role="row" aria-rowindex={1} style={{ ...grid, ...width, height: HEAD }}
      className="sticky top-0 z-10 grid items-center gap-3 border-b border-l-3 border-line border-l-transparent bg-raised px-3.5 text-[12.5px] text-muted">
      <span role="columnheader" className="flex"><input type="checkbox" aria-label="Select all listed alerts" className="size-3.5 accent-accent" disabled={!listed.length}
        checked={chosen > 0 && chosen === listed.length} ref={element => { if (element) element.indeterminate = chosen > 0 && chosen < listed.length }}
        onChange={event => onSelect(listed, event.target.checked)} /></span>
      {shown.map(([id, { name }]) => {
        const isSorted = sorting.column === id, Arrow = sorting.down ? ArrowDown : ArrowUp
        // up, down, and back to the order of Nagstamon
        const next = !isSorted ? { column: id, down: false } : sorting.down ? { column: '', down: false } : { column: id, down: true }
        return <span key={id} role="columnheader" aria-sort={isSorted ? sorting.down ? 'descending' : 'ascending' : undefined} className="flex min-w-0">
          {onSort && isSortable(id) ? <button type="button" onClick={() => onSort(next)} className={cn('flex min-h-6 min-w-0 items-center gap-1 hover:text-text', isSorted && 'text-text')}>
            <span className="truncate">{name}</span>{isSorted && <Arrow size={13} aria-hidden className="shrink-0" />}</button> : <span className="truncate">{name}</span>}
        </span>
      })}
    </div>
    {!items.length && children}
    <div role="rowgroup" className="relative" style={{ ...width, height: rows.getTotalSize() }}>
      {visible.map(row => {
        const item = items[row.index]!, isActive = row.index === at
        const common = {
          id: `alert-${row.index}`, role: 'row', 'data-active': isActive, 'aria-rowindex': row.index + 2, onClick: (event: MouseEvent) => click(event, row.index),
        }
        const place = { height: row.size, transform: `translateY(${row.start}px)` }
        const line = cn('absolute inset-x-0 top-0 grid cursor-pointer items-center gap-3 border-b border-l-3 border-b-line px-3.5 text-[length:var(--row-text)]',
          isActive ? 'bg-selected' : 'hover:bg-raised')
        const checkbox = (label: string, checked: boolean, some = false, disabled = false) => <span role="gridcell" className="flex">
          <input type="checkbox" tabIndex={-1} aria-label={label} checked={checked} disabled={disabled} className="size-3.5 accent-accent" readOnly
            ref={element => { if (element) element.indeterminate = some }}
            onClick={event => { event.stopPropagation(); onUse(); toggle(row.index, event.shiftKey) }} /></span>
        if (item.kind === 'group') {
          const members = item.alerts.map(getKey), count = members.filter(key => selected.has(key)).length
          const Arrow = item.open ? ChevronDown : ChevronRight
          return <div key={row.key} {...common} aria-expanded={item.open} style={{ ...place, gridTemplateColumns: `${BOX}px 118px 1fr` }}
            className={cn(line, 'border-l-transparent bg-raised')}>
            {checkbox(`Select all alerts of ${item.name}`, count === members.length, count > 0 && count < members.length)}
            <span role="gridcell" title="The worst status in it" className="flex min-w-0"><StatusBadge status={item.worst} /></span>
            <span role="gridcell" className="flex min-w-0 items-center gap-2">
              <button type="button" tabIndex={-1} aria-label={`${item.open ? 'Close' : 'Open'} ${item.name}`} className="flex size-6 items-center justify-center"
                onClick={event => { event.stopPropagation(); onFold(item.key) }}><Arrow size={15} aria-hidden /></button>
              <b className="truncate font-semibold">{item.name}</b><span className="whitespace-nowrap text-muted">{item.alerts.length} alerts</span></span>
          </div>
        }
        const now = open.get(item.key), alert = now ?? item.alert, mark = now && news.get(item.key), isSelected = selected.has(item.key)
        return <div key={row.key} {...common} aria-selected={isSelected} style={{ ...place, ...grid }}
          className={cn(line, !now ? 'border-l-transparent text-muted line-through' : alert.handled ? 'border-l-transparent text-muted' : EDGES[getSeverity(alert.status)])}>
          {checkbox(`Select ${getName(alert)}`, isSelected, false, !now)}
          {shown.map(([id, column]) => {
            if (id === 'status') return <span key={id} role="gridcell" className="flex min-w-0">
              {now ? <StatusBadge status={alert.status} handled={alert.handled} /> : <span className="inline-block no-underline">Over</span>}</span>
            const text = id === 'stage' ? stages.get(alert.stage) ?? alert.stage : column.text(alert)
            if (id === 'host') return <span key={id} role="gridcell" title={text} className="flex min-w-0 items-center gap-2">
              <b className="truncate font-semibold">{text}</b>
              {mark && <span title={mark} className="shrink-0 rounded border border-accent px-1 text-[11.5px] leading-4 text-accent">{mark === 'New' ? mark : 'Worse'}</span>}</span>
            return <span key={id} role="gridcell" title={id === 'duration' ? alert.duration : text} className={cn('truncate', id === 'priority' || id === 'duration' ? 'tabular-nums' : id !== 'service' && 'text-muted')}>{text}</span>
          })}
        </div>
      })}
    </div>
  </div>
}
