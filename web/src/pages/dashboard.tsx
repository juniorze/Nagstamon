import { useState } from 'react'
import { useRead } from '../api.ts'
import { DataTable, Section } from '../components/data-table.tsx'
import { SeverityMark } from '../components/status.tsx'
import { TrendChart, type Trend } from '../components/trend.tsx'
import { Choice } from '../components/ui.tsx'
import { countStates, getAge, type Status } from '../model.ts'
import { getSeverity } from '../severity.ts'
import { useTools } from '../tools.ts'
import { MONITORS, PageLayout } from './layout.tsx'

type Cell = { number: number, observed: number | null }
type Heatmap = { cells: Cell[][], unknown: number }
type Rows = { headers: string[], rows: string[][] }
type Overview = {
  coverage: string, automation: string, enabled: boolean, numbers: Record<string, string | number>, response: Rows, ranking: Rows,
  heatmaps: Record<string, Record<string, Heatmap>>, trends: Record<string, Record<string, Trend>>,
}
const PERIODS = { 86400: 'Last 24 hours', 604800: 'Last 7 days', 2419200: 'Last 4 weeks', 7257600: 'Last 12 weeks' }
const METRICS = { new: 'New alerts', acknowledged: 'Acknowledgements' }, ZONES = { local: 'Local time', utc: 'UTC' }
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const EVERY = 300_000

function Tile({ name, value, state }: { name: string, value: string | number, state?: string }) {
  return <div className="solid min-w-32 rounded-lg px-3.5 py-2"><b className="block text-2xl font-semibold tabular-nums">{value}</b>
    <span className="flex items-center gap-1.5 text-muted">{state && <SeverityMark severity={getSeverity(state)} />}{name}</span></div>
}
const Tiles = ({ children }: { children: React.ReactNode }) => <div className="flex flex-wrap gap-2.5">{children}</div>

function HeatmapTable({ heatmap }: { heatmap: Heatmap }) {
  const highest = Math.max(...heatmap.cells.flat().map(cell => cell.number), 1)
  return <>
    <div className="solid relative overflow-x-auto rounded-lg p-2" role="region" aria-label="Hours of the week" tabIndex={0}><table className="w-full border-separate border-spacing-0.5 text-center text-[12.5px] tabular-nums">
      <thead><tr className="text-muted"><th><span className="sr-only">Day</span></th>{heatmap.cells[0]?.map((_, hour) => <th key={hour} scope="col" className="font-normal">{String(hour).padStart(2, '0')}</th>)}</tr></thead>
      <tbody>{heatmap.cells.map((hours, day) => <tr key={day}><th scope="row" className="pr-2 text-left font-normal text-muted">{WEEKDAYS[day]}</th>
        {hours.map(({ number, observed }, hour) => {
          const name = `${WEEKDAYS[day]} ${String(hour).padStart(2, '0')}:00`
          if (observed === null) return <td key={hour} title={`${name}: not part of the period`} />
          if (!observed && !number) return <td key={hour} title={`${name}: not observed`} className="text-muted">-</td>
          // never so strong that the number in it is hard to read
          const strength = number ? 8 + 37 * number / highest : 0
          return <td key={hour} title={`${name}: ${number}, observed ${Math.floor(observed * 100)} % of the time`} className={number ? 'min-w-7 rounded-sm py-1' : 'min-w-7 rounded-sm py-1 text-muted'}
            style={{ backgroundColor: `color-mix(in srgb, var(--accent) ${strength}%, var(--surface))` }}>{number}{observed < 0.95 && '*'}</td>
        })}</tr>)}</tbody></table></div>
    <p className="mt-1.5 text-muted">- means not observed, * observed only in part.{heatmap.unknown > 0 && ` ${heatmap.unknown} more happened while nobody observed, their hour is not known.`}</p></>
}

export function DashboardPage({ status }: { status: Status }) {
  const { version } = useTools()
  const [period, setPeriod] = useState('604800'), [monitor, setMonitor] = useState(''), [metric, setMetric] = useState('new'), [zone, setZone] = useState('local')
  const { data, problem } = useRead<Overview>(`/api/overview?${new URLSearchParams({ period, monitor })}`, EVERY, version)
  const { alerts, monitors } = status, unattended = alerts.filter(alert => alert.stage === 'new' && !alert.handled)
  const priorities = [...Map.groupBy(alerts, alert => alert.priority)].sort(([one], [other]) => one - other)
  return <PageLayout title="Dashboard">
    <Tiles>
      <Tile name="Open alerts" value={alerts.length} /><Tile name="Not attended" value={unattended.length} />
      <Tile name="Oldest not attended" value={unattended.length ? getAge(Math.max(...unattended.map(alert => alert.seconds ?? 0))) : '-'} />
      {priorities.map(([priority, { length }]) => <Tile key={priority} name={`Priority P${priority}`} value={length} />)}
      {countStates(alerts, []).map(([state, number]) => <Tile key={state} name={state} value={number} state={state} />)}</Tiles>
    <Section title="Monitors"><DataTable empty="No monitor is enabled." table={{
      title: 'Monitors', headers: ['Monitor', 'Alerts', 'Not handled', 'Source'], rows: monitors.map(({ name, known, source }) => {
        const own = alerts.filter(alert => alert.monitor === name)
        return [name, known ? String(own.length) : '?', known ? String(own.filter(alert => !alert.handled).length) : '?', source]
      }),
    }} /></Section>
    <Section title="History">
      <div className="flex flex-wrap items-center gap-4"><Choice label="Period" value={period} options={PERIODS} onChange={event => setPeriod(event.target.value)} />
        <Choice label="Monitor" value={monitor} options={MONITORS(monitors.map(({ name }) => name))} onChange={event => setMonitor(event.target.value)} /></div>
      <p role="status" className="mt-2 max-w-[90ch] text-muted">{problem ? `The history is not up to date: ${problem}` : !data ? 'Reading the history...'
        : `Observed: ${data.coverage} of the period. ${data.automation.replace(/\.$/, '')}. Updated every 5 minutes.${data.enabled ? '' : ' The history is switched off in the settings, nothing new is added.'}`}</p>
    </Section>
    {data && <>
      <Tiles>{Object.entries(data.numbers).map(([name, value]) => <Tile key={name} name={name} value={value} />)}</Tiles>
      <Section title="When it happens">
        <div className="mb-2 flex flex-wrap gap-4"><Choice label="Count" value={metric} options={METRICS} onChange={event => setMetric(event.target.value)} />
          <Choice label="Time zone" value={zone} options={ZONES} onChange={event => setZone(event.target.value)} /></div>
        <TrendChart key={`${data.trends[metric]![zone]![0]?.begin} ${metric}`} name={METRICS[metric as keyof typeof METRICS]} trend={data.trends[metric]![zone]!} unknown={data.heatmaps[metric]![zone]!.unknown} /></Section>
      <Section title="Hours of the week"><HeatmapTable heatmap={data.heatmaps[metric]![zone]!} /></Section>
      <Section title="Response times"><DataTable table={{ title: 'Response times', ...texts(data.response) }} empty="Nothing in this period." /></Section>
      <Section title="Most frequent alerts"><DataTable table={{ title: 'Most frequent alerts', ...texts(data.ranking) }} empty="Nothing in this period." /></Section></>}
  </PageLayout>
}
const texts = ({ headers, rows }: Rows) => ({ headers, rows: rows.map(row => row.map(String)) })
