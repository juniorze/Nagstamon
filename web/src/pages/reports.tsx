import { useState } from 'react'
import { copyText, explain, saveFile, useRead, type SavedFile } from '../api.ts'
import { DataTable, Section, type Table } from '../components/data-table.tsx'
import { Button, Choice } from '../components/ui.tsx'
import { read } from '../feed.ts'
import { useTools } from '../tools.ts'
import { MONITORS, PageLayout } from './layout.tsx'

const KINDS = { shift: 'Shift report', recurrence: 'Recurrence', response: 'Response times', availability: 'Availability' }
// in the order as written, numbers as names would be sorted
const PERIODS = { 28800: 'Last 8 hours', 43200: 'Last 12 hours', 86400: 'Last 24 hours', 604800: 'Last 7 days', 2592000: 'Last 30 days', '': 'From ... to ...' }
const FIELD = 'h-7 rounded-md border border-control bg-raised px-2'

export function ReportsPage({ monitors, isShown }: { monitors: string[], isShown: boolean }) {
  const { tell, openEntry, openForm, version } = useTools()
  const [kind, setKind] = useState('shift'), [monitor, setMonitor] = useState(''), [period, setPeriod] = useState('28800'), [since, setSince] = useState(''), [until, setUntil] = useState('')
  const isReady = Boolean(period || since && until)
  const query = { kind, monitor, period, ...!period && isReady && { since: String(new Date(since).getTime() / 1000), until: String(new Date(until).getTime() / 1000) } }
  const { data, problem } = useRead<{ note: string, notes: string[], tables: Table[] }>(isShown && isReady ? `/api/report?${new URLSearchParams(query)}` : null, 0, version)
  async function take(format: 'txt' | 'csv' | 'json') {
    try {
      const file = await read<SavedFile>(`/api/report?${new URLSearchParams({ ...query, format })}`)
      tell(format === 'txt' ? await copyText(file.text, 'The whole report was') : saveFile(file))
    } catch (error) {
      tell(explain(error), true)
    }
  }
  return <PageLayout title="Reports" problem={problem && `This report is not available: ${problem}`} note={!isReady ? 'Choose when it begins and ends.' : data ? [data.note, ...data.notes].join(' ') : problem ? '' : 'Reading the history...'} bar={<>
    <Choice label="Report" value={kind} options={KINDS} onChange={event => setKind(event.target.value)} />
    <Choice label="Monitor" value={monitor} options={MONITORS(monitors)} onChange={event => setMonitor(event.target.value)} />
    <Choice label="Period" value={period} options={PERIODS} onChange={event => setPeriod(event.target.value)} />
    {!period && <><input type="datetime-local" aria-label="From" value={since} onChange={event => setSince(event.target.value)} className={FIELD} />
      <input type="datetime-local" aria-label="To" value={until} onChange={event => setUntil(event.target.value)} className={FIELD} /></>}
    <div className="ml-auto flex flex-wrap gap-2">
      <Button disabled={!isReady} onClick={() => take('txt')}>Copy</Button><Button disabled={!isReady} onClick={() => take('csv')}>Export CSV</Button>
      <Button disabled={!isReady} onClick={() => take('json')}>Export JSON</Button>
      {period && kind === 'shift' && <Button onClick={() => openForm('handover', `${period} ${monitor}`)}>Shift handover</Button>}
      <Button look="quiet" onClick={() => openEntry('reports', 'Reports')}>Open the window (PDF)</Button></div></>}>
    {data?.tables.map((table, index) => <Section key={index} title={table.title}><DataTable table={table} /></Section>)}
  </PageLayout>
}
