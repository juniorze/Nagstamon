import { useEffect, useRef, useState } from 'react'
import { explain } from '../api.ts'
import { DataTable, type Table } from '../components/data-table.tsx'
import { Button, Choice } from '../components/ui.tsx'
import { read } from '../feed.ts'
import { useTools } from '../tools.ts'
import { MONITORS, PageLayout } from './layout.tsx'

type Answer = { note: string, next: Record<string, string> | null, tables: [Table] }
type Found = { table: Table, next: Answer['next'], note: string }
const PERIODS = { 86400: 'Last 24 hours', 604800: 'Last 7 days', 2592000: 'Last 30 days', '': 'Everything' }
const TYPING = 300

export function HistoryPage({ monitors, isShown }: { monitors: string[], isShown: boolean }) {
  const { showDetails, openEntry, tell, version } = useTools()
  const [text, setText] = useState(''), [monitor, setMonitor] = useState(''), [period, setPeriod] = useState('604800')
  const [found, setFound] = useState<Found | null>(null), [problem, setProblem] = useState(''), [isBusy, setBusy] = useState(true)
  const number = useRef(0)

  async function search(before: Found | null) {
    // only the answer to the latest question matters
    const own = ++number.current
    setBusy(true)
    try {
      const { tables: [table], next, note } = await read<Answer>(`/api/history?${new URLSearchParams({ text, monitor, period, ...before?.next })}`)
      if (own !== number.current) return
      setFound({ next, note, table: before ? { ...table, rows: [...before.table.rows, ...table.rows], ids: [...before.table.ids!, ...table.ids!] } : table })
      setProblem('')
    } catch (error) {
      if (own !== number.current) return
      setProblem(`The history could not be read: ${explain(error)}`)
      if (!before) setFound(null)
    }
    setBusy(false)
  }
  useEffect(() => {
    if (!isShown) return
    const timer = setTimeout(() => void search(null), TYPING)
    return () => clearTimeout(timer)
    // eslint-disable-next-line
  }, [text, monitor, period, isShown, version])

  async function open(index: number) {
    const { headers, rows, ids } = found!.table, cells = rows[index]!
    try {
      const { text: events } = await read<{ text: string }>(`/api/events?${new URLSearchParams({ id: String(ids![index]) })}`)
      showDetails({ title: [cells[3], cells[4]].filter(Boolean).join(' - '), values: headers.map((name, column) => [name, cells[column] ?? '']), text: events, buttons: [] })
    } catch (error) {
      tell(explain(error), true)
    }
  }
  return <PageLayout title="History" problem={problem} note={isBusy ? 'Searching...' : found ? `${found.table.rows.length} alerts${found.next ? ' shown, there are older ones' : ''}. ${found.note}` : ''} bar={<>
    <input type="search" aria-label="Search the history" placeholder="Host, service, text" value={text} onChange={event => setText(event.target.value)}
      className="h-7 w-60 rounded-md border border-control bg-raised px-2 placeholder:text-muted" />
    <Choice label="Monitor" value={monitor} options={MONITORS(monitors)} onChange={event => setMonitor(event.target.value)} />
    <Choice label="Period" value={period} options={PERIODS} onChange={event => setPeriod(event.target.value)} />
    <Button look="quiet" className="ml-auto" onClick={() => openEntry('history', 'History')}>Open the window</Button></>}>
    {found && <DataTable table={found.table} onOpen={open} />}
    {found?.next && <div><Button disabled={isBusy} onClick={() => void search(found)}>Load older ones</Button></div>}
  </PageLayout>
}
