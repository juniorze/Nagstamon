import { useMemo, useState } from 'react'
import { Bell, Component, Ellipsis, Pause, Play, Search } from 'lucide-react'
import { AlertTable } from './components/alert-table.tsx'
import { ConnectionStatus, Kpi, SeverityMark, StaleNotice, StateMessage, StatusBadge, type Connection } from './components/status.tsx'
import { ActionDialog, Button, Choice, cn, Hint, IconButton, Menu } from './components/ui.tsx'
import type { Density } from './density.ts'
import { makeSample } from './sample-data.ts'
import { getSeverity, SEVERITIES, type Severity } from './severity.ts'

const PAGES = { alerts: ['Alerts', Bell], components: ['Components', Component] } as const
type Page = keyof typeof PAGES
const root = document.documentElement

export function Sample() {
  const [page, setPage] = useState<Page>('alerts')
  const [density, setDensity] = useState<Density>('comfortable')
  const [paused, setPaused] = useState(false)
  const [told, setTold] = useState('')

  return <div className="glow grid h-full grid-cols-[156px_minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)] gap-2.5 p-2.5
    max-lg:grid-cols-1 max-lg:grid-rows-[auto_auto_minmax(0,1fr)]">
    <nav aria-label="Pages" className="glass row-span-2 flex flex-col gap-0.5 rounded-xl p-2.5 max-lg:row-span-1 max-lg:flex-row">
      <span className="px-2.5 pt-0.5 pb-2.5 text-[15px] font-semibold max-lg:py-1">DashManage</span>
      {(Object.keys(PAGES) as Page[]).map(name => {
        const [text, Icon] = PAGES[name]
        return <button key={name} type="button" aria-current={page === name ? 'page' : undefined} onClick={() => setPage(name)}
          className="flex items-center gap-2.5 rounded-md px-2.5 py-1 text-left text-muted transition-colors hover:text-text
            aria-[current]:bg-selected aria-[current]:text-text"><Icon size={16} aria-hidden />{text}</button>
      })}
    </nav>
    <header className="glass flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl px-4 py-2">
      <b className="font-semibold">Sample with made-up data</b>
      <ConnectionStatus state={paused ? 'paused' : 'live'} detail={paused ? '3 updates waiting' : '3 s ago'} />
      <Button aria-pressed={paused} onClick={() => setPaused(!paused)}>
        {paused ? <Play size={14} aria-hidden /> : <Pause size={14} aria-hidden />}{paused ? 'Resume' : 'Pause view'}</Button>
      <div className="ml-auto flex flex-wrap items-center gap-x-4 gap-y-2">
        <Choice label="Theme" defaultValue={root.dataset.theme} options={{ dark: 'Dark', light: 'Light' }}
          onChange={event => { root.dataset.theme = event.target.value }} />
        <Choice label="Density" value={density} options={{ compact: 'Compact', comfortable: 'Comfortable', expanded: 'Expanded' }}
          onChange={event => { root.dataset.density = event.target.value; setDensity(event.target.value as Density) }} />
        <label className="inline-flex items-center gap-2 text-muted"><input type="checkbox" className="size-4 accent-accent"
          defaultChecked={root.dataset.effects === 'reduced'}
          onChange={event => { root.dataset.effects = event.target.checked ? 'reduced' : 'full' }} />Fewer effects</label>
      </div>
    </header>
    {page === 'alerts' ? <Alerts density={density} tell={setTold} /> : <Components tell={setTold} />}
    <p role="status" className="sr-only">{told}</p>
  </div>
}

function Alerts({ density, tell }: { density: Density, tell: (text: string) => void }) {
  const [count, setCount] = useState(50)
  const [search, setSearch] = useState('')
  const [only, setOnly] = useState<Severity | null>(null)
  const [active, setActive] = useState<string | null>('1')
  const all = useMemo(() => makeSample(count), [count])
  const totals = useMemo(() => {
    const found = Object.fromEntries(SEVERITIES.map(severity => [severity, 0])) as Record<Severity, number>
    for (const alert of all) found[getSeverity(alert.status)]++
    return found
  }, [all])
  const listed = useMemo(() => {
    const wanted = search.trim().toLowerCase()
    return all.filter(alert => (!only || getSeverity(alert.status) === only)
      && (!wanted || [alert.host, alert.service, alert.info, alert.status, alert.monitor].join('\n').toLowerCase().includes(wanted)))
  }, [all, only, search])
  const chosen = all.find(alert => alert.id === active)
  const isListed = listed.some(alert => alert.id === active)

  return <div className="grid min-h-0 grid-cols-[minmax(0,1fr)_304px] gap-2.5 max-lg:grid-cols-1 max-lg:grid-rows-[minmax(0,3fr)_minmax(0,2fr)]">
    <main className="solid flex min-h-0 flex-col overflow-hidden rounded-xl">
      <h1 className="sr-only">Alerts</h1>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-3.5 py-2">
        <Kpi value={all.length} label="open" />
        {SEVERITIES.filter(severity => totals[severity] > 0).map(severity =>
          <Button key={severity} aria-pressed={only === severity} onClick={() => setOnly(only === severity ? null : severity)}>
            <SeverityMark severity={severity} /><span className="capitalize">{severity}</span>
            <b className="font-semibold tabular-nums">{totals[severity]}</b></Button>)}
        <label className="ml-auto flex h-7 w-60 items-center gap-2 rounded-md border border-control bg-raised px-2 focus-within:outline-2
          focus-within:outline-accent"><Search size={14} aria-hidden className="text-muted" />
          <input type="search" aria-label="Search" placeholder="Search" value={search} onChange={event => setSearch(event.target.value)}
            className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted" /></label>
        <Choice label="Alerts" value={count} options={{ 0: '0', 50: '50', 1000: '1,000', 10000: '10,000' }}
          onChange={event => setCount(Number(event.target.value))} />
      </div>
      <div className="border-b border-line px-3.5 py-1.5"><StaleNotice>zabbix-lab does not answer since 00:41. Its alerts may be out of date.</StaleNotice></div>
      <AlertTable alerts={listed} active={active} onActivate={setActive} density={density} />
    </main>
    <aside aria-label="Selected alert" className="glass min-h-0 overflow-auto rounded-xl p-4">
      {!chosen ? <StateMessage kind="empty" title="No alert selected">Choose one in the list.</StateMessage> : <>
        <StatusBadge status={chosen.status} />
        <h2 className="mt-0.5 text-[17px] font-semibold wrap-anywhere">{chosen.host}</h2>
        {!isListed && <p className="text-muted">Hidden by the search or the filters.</p>}
        <p className="solid my-3 rounded-md px-3 py-2 font-mono text-[13px] wrap-anywhere">{chosen.info}</p>
        <Actions target={`${chosen.host} ${chosen.service}`} tell={tell} />
        <dl className="mt-4 grid grid-cols-[96px_1fr] gap-x-3 gap-y-1.5">
          {[['Service', chosen.service || 'The host itself'], ['Priority', chosen.priority], ['Duration', chosen.duration], ['Monitor', chosen.monitor],
            ['Responsible', chosen.responsible || 'Nobody'], ['Handled', chosen.handled ? 'Acknowledged' : 'No']].map(([name, value]) =>
            <div key={name} className="contents"><dt className="text-muted">{name}</dt><dd className="wrap-anywhere">{value}</dd></div>)}
        </dl></>}
    </aside>
  </div>
}

function Actions({ target, tell }: { target: string, tell: (text: string) => void }) {
  const [note, setNote] = useState('')
  const say = (text: string) => { setNote(text); tell(text) }
  return <>
    <div className="flex flex-wrap gap-2">
      <ActionDialog trigger={<Button look="primary">Acknowledge...</Button>} title="Acknowledge" description={target} confirm="Acknowledge"
        onConfirm={() => say('This is a sample, nothing was sent.')}>
        <label className="mt-4 block text-muted">Comment
          <textarea rows={3} className="mt-1 block w-full rounded-md border border-control bg-surface px-2.5 py-1.5 text-text" /></label>
      </ActionDialog>
      <Button onClick={() => say('This is a sample, nothing was sent.')}>Recheck</Button>
      <Menu trigger={<Button aria-label="More actions" className="px-1.5"><Ellipsis size={16} aria-hidden /></Button>}
        items={['Take over', 'Schedule downtime', 'Open in monitor'].map(text => ({ text, run: () => say('This is a sample, nothing was sent.') }))} />
    </div>
    {note && <p className="mt-2 text-muted">{note}</p>}
  </>
}

function Components({ tell }: { tell: (text: string) => void }) {
  const states: Connection[] = ['live', 'reconnecting', 'disconnected', 'paused']
  return <main className="solid min-h-0 overflow-auto rounded-xl p-5">
    <h1 className="text-[17px] font-semibold">Components</h1>
    <Group title="Status, as the monitor tells it">
      {['DISASTER', 'DOWN', 'UNREACHABLE', 'CRITICAL', 'HIGH', 'AVERAGE', 'WARNING', 'UNKNOWN', 'PENDING', 'INFORMATION', 'OK', 'UP'].map(status =>
        <StatusBadge key={status} status={status} />)}
    </Group>
    <Group title="Already handled"><StatusBadge status="CRITICAL" handled /><StatusBadge status="WARNING" handled /></Group>
    <Group title="Connection of the page to Nagstamon">{states.map(state => <ConnectionStatus key={state} state={state} detail="3 s ago" />)}</Group>
    <Group title="Out of date"><StaleNotice>zabbix-lab does not answer since 00:41. Its alerts may be out of date.</StaleNotice></Group>
    <Group title="Numbers"><Kpi value={48} label="open" /><Kpi value={5} label="critical" severity="critical" /><Kpi value={0} label="high" severity="high" /></Group>
    <Group title="Buttons">
      <Button look="primary">Primary</Button><Button>Normal</Button><Button aria-pressed>Pressed</Button><Button look="quiet">Quiet</Button>
      <Button disabled>Not available</Button><IconButton name="Search"><Search size={16} aria-hidden /></IconButton>
      <Hint text="Hints also open with the keyboard"><Button>With a hint</Button></Hint>
    </Group>
    <Group title="Dialog and menu"><div><Actions target="srv-db-01 Disk /var" tell={tell} /></div></Group>
    <Group title="Surfaces">
      <div className="glow flex gap-3 rounded-xl p-4">
        {[['solid', 'Tables, logs, forms'], ['glass', 'Frame and side panel']].map(([look, text]) =>
          <div key={look} className={cn(look, 'w-44 rounded-xl p-3')}><b className="font-semibold capitalize">{look}</b><p className="text-muted">{text}</p></div>)}
      </div>
    </Group>
    <Group title="States of a list">
      <StateMessage kind="loading" title="Loading alerts" /><StateMessage kind="empty" title="No open alerts">Last checked 3 s ago.</StateMessage>
      <StateMessage kind="error" title="Nagstamon does not answer">The list is from 01:12. Trying again in 5 s.</StateMessage>
    </Group>
  </main>
}

function Group({ title, children }: { title: string, children: React.ReactNode }) {
  return <section className="border-b border-line py-4 last:border-0"><h2 className="mb-2.5 text-muted">{title}</h2>
    <div className="flex flex-wrap items-center gap-x-5 gap-y-3">{children}</div></section>
}
