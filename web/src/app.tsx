import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import {
  Bell, BellOff, BookOpen, Boxes, ChartColumn, CircleAlert, Command as CommandIcon, Ellipsis, Filter, History, House, Layers, ListTree, Map as MapIcon, Pause, Phone, Play, Search, Send,
  Server, Settings, SlidersHorizontal, Users, Waypoints, Workflow, X, Zap, type LucideIcon,
} from 'lucide-react'
import { ActionDialog, makeOrder, type Order } from './components/action-dialog.tsx'
import { Actions } from './components/actions.tsx'
import { AlertTable, COLUMNS, DEFAULT_COLUMNS, FIXED } from './components/alert-table.tsx'
import { Details } from './components/details.tsx'
import { Frame } from './components/frame.tsx'
import { Palette, type Entry } from './components/palette.tsx'
import { ConnectionStatus, Kpi, SeverityMark, StaleNotice, StateMessage } from './components/status.tsx'
import { Button, Check, Choice, cn, Panel } from './components/ui.tsx'
import type { Action } from './commands.ts'
import type { Density } from './density.ts'
import { Feed, getView, post, signIn } from './feed.ts'
import { arrange, arrangeShift, compare, countStates, EVERYTHING, FILTERS, getKey, GROUPS, search, searchShift, type Alert, type Item, type Question, type ShiftQuestion, type Sorting, type Status } from './model.ts'
import { DashboardPage } from './pages/dashboard.tsx'
import { HistoryPage } from './pages/history.tsx'
import { ListingPage } from './pages/listing.tsx'
import { MorePage } from './pages/more.tsx'
import { ReportsPage } from './pages/reports.tsx'
import { SettingsPage } from './pages/settings.tsx'
import { getKeyOf, getPage, LISTINGS, PAGES, type Page } from './route.ts'
import { getSeverity } from './severity.ts'
import { makeView, type View } from './view.ts'

const root = document.documentElement
const feed = new Feed()
// ms: nothing moves in the table right after the user did something there, but new alerts must not wait forever
const IN_USE = 8000, MAX_HELD = 30000, NOTE_SHOWN = 12000, SAVE_AFTER = 1000
const USUAL: Required<View> = { theme: 'dark', density: 'comfortable', reduced: false, columns: DEFAULT_COLUMNS, sorting: { column: '', down: false }, group: '' }
const THEMES = { dark: 'Dark', light: 'Light', night: 'Night shift', contrast: 'High contrast' }
const DENSITIES = { compact: 'Compact', comfortable: 'Comfortable', expanded: 'Expanded' }
const ICONS: Record<Page, LucideIcon> = {
  alerts: Bell, dashboard: House, shift: Users, snoozed: BellOff, incidents: Layers, history: History, reports: ChartColumn, tree: ListTree, maps: MapIcon,
  relations: Waypoints, systems: Boxes, oncall: Phone, runbooks: BookOpen, triage: Filter, runs: Workflow, deliveries: Send, monitors: Server, actions: Zap,
  settings: Settings, nagstamon: Ellipsis,
}
const SHIFT_COLUMNS = ['priority', 'host', 'service', 'status', 'duration', 'sla', 'responsible', 'stage', 'tickets', 'monitor']
const SHIFT_FILTERS = Object.entries(FILTERS).filter(([filter]) => filter), NO_SORTING: Sorting = { column: '', down: false }
// what is chosen or typed there stays while another page is shown
const KEPT: Page[] = ['history', 'reports', 'settings']
const getTime = (status: Status) => new Date(status.generated * 1000).toLocaleTimeString()

function Age({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = Math.max(0, Math.round(now / 1000 - since))
  return <span className="tabular-nums">{seconds < 60 ? `${seconds} s ago` : `${Math.floor(seconds / 60)} min ago`}</span>
}

function countShift(alerts: Alert[]) {
  const numbers = new Map<string, number>()
  for (const { stage, filters } of alerts) for (const name of [stage, ...filters]) numbers.set(name, (numbers.get(name) ?? 0) + 1)
  return numbers
}

export function App() {
  const { status: live, memory, connection, problem } = useSyncExternalStore(feed.subscribe, feed.read)
  const [frozen, setFrozen] = useState<Status | null>(null)
  const [theme, setTheme] = useState(USUAL.theme)
  const [density, setDensity] = useState(USUAL.density)
  const [isReduced, setReduced] = useState(USUAL.reduced)
  const [columns, setColumns] = useState(USUAL.columns)
  const [question, setQuestion] = useState<Question>(EVERYTHING)
  const [sorting, setSorting] = useState<Sorting>(USUAL.sorting)
  const [group, setGroup] = useState(USUAL.group)
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set())
  const [active, setActive] = useState<string | null>(null)
  const [last, setLast] = useState<Alert | null>(null)
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())
  const [order, setOrder] = useState<Order | null>(null)
  const [note, setNote] = useState({ text: '', isProblem: false })
  const [page, setPage] = useState(() => getPage(location.hash)), [visited, setVisited] = useState<ReadonlySet<Page>>(new Set([page]))
  const [shift, setShift] = useState<ShiftQuestion>({ stages: [], filters: [] })
  // counts what may have changed what the pages show, and the logins
  const [version, setVersion] = useState(0), [logins, setLogins] = useState(0)
  const [told, setTold] = useState('')
  const [isSearching, setSearching] = useState(false)
  const [reveal, setReveal] = useState<{ key: string } | null>(null)
  // what Nagstamon keeps, null as long as it is not known
  const [kept, setKept] = useState<string | null>(null)
  const [keeping, setKeeping] = useState('')
  const panel = useRef<HTMLElement>(null), main = useRef<HTMLElement>(null), used = useRef(0), toPanel = useRef(false), pageBefore = useRef(page)
  const status = frozen ?? live

  useEffect(feed.start, [])
  const tell = useCallback((text: string, isProblem = false) => setNote({ text, isProblem }), [])
  const refresh = useCallback(() => { setVersion(before => before + 1); void feed.refresh() }, [])
  const go = useCallback((wanted: Page) => { location.hash = wanted }, [])
  useEffect(() => {
    const follow = async () => {
      const key = getKeyOf(location.hash), wanted = getPage(location.hash)
      setPage(wanted)
      setVisited(before => before.has(wanted) ? before : new Set([...before, wanted]))
      if (!key) return
      // opened again by the menu, in the same tab
      history.replaceState(null, '', '#alerts')
      await signIn(key).catch(() => {})
      feed.connect()
      setLogins(before => before + 1)
      setVersion(before => before + 1)
    }
    addEventListener('hashchange', follow)
    return () => removeEventListener('hashchange', follow)
  }, [])
  // who uses the keyboard goes on in the page which was opened
  useEffect(() => {
    if (pageBefore.current === page) return
    pageBefore.current = page
    ;(toPanel.current ? panel : main).current?.focus()
    toPanel.current = false
    // the menu may be longer than its place
    document.querySelector('nav [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [page])
  const use = (view: Required<View>) => {
    setTheme(view.theme)
    setDensity(view.density)
    setReduced(view.reduced)
    setColumns(view.columns)
    setSorting(view.sorting)
    setGroup(view.group)
  }
  useEffect(() => {
    getView().then(view => {
      use({ ...USUAL, ...view })
      setKept(JSON.stringify(makeView({ ...USUAL, ...view }, USUAL)))
      setKeeping('')
    }, () => setKeeping('What you choose here is only kept until this page is closed, Nagstamon did not tell the last view.'))
  }, [logins])
  const view = JSON.stringify(makeView({ theme, density, reduced: isReduced, columns, sorting, group }, USUAL))
  useEffect(() => {
    if (kept === null || kept === view) return
    const timer = setTimeout(() => {
      // the same is not tried again and again, the next choice is
      setKept(view)
      post('/api/view', { view: JSON.parse(view) }).then(() => setKeeping(''), error => setKeeping(`The view could not be kept: ${(error as Error).message}.`))
    }, SAVE_AFTER)
    return () => clearTimeout(timer)
  }, [view, kept])
  useEffect(() => {
    Object.assign(root.dataset, { theme, density, effects: isReduced ? 'reduced' : 'full' })
  }, [theme, density, isReduced])
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== 'k' || !(event.ctrlKey || event.metaKey)) return
      event.preventDefault()
      setSearching(open => !open)
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])

  // also behind a paused view
  const urgent = useMemo(() => live?.alerts.filter(alert => memory.news.has(getKey(alert)) && !alert.handled && getSeverity(alert.status) === 'critical').length ?? 0, [live, memory.news])
  const urgentBefore = useRef(0)
  useEffect(() => {
    if (urgent > urgentBefore.current) setTold(`${urgent} new critical ${urgent === 1 ? 'alert' : 'alerts'}`)
    urgentBefore.current = urgent
  }, [urgent])
  useEffect(() => { if (live) document.title = `${live.alerts.length} alerts - DashManage` }, [live])

  // good news go away by themselves, a problem stays until somebody has read it
  useEffect(() => {
    if (!note.text || note.isProblem) return
    const timer = setTimeout(() => tell(''), NOTE_SHOWN)
    return () => clearTimeout(timer)
  }, [note, tell])

  const liveKeys = useMemo(() => new Set(live?.alerts.map(getKey)), [live])
  // what is over can not be chosen anymore
  useEffect(() => {
    setSelected(before => [...before].every(key => liveKeys.has(key)) ? before : new Set([...before].filter(key => liveKeys.has(key))))
  }, [liveKeys])

  const open = useMemo(() => new Map(status?.alerts.map(alert => [getKey(alert), alert])), [status])
  const isShift = page === 'shift', isList = isShift || page === 'alerts'
  const found = useMemo(() => !status ? [] : isShift ? searchShift(status.alerts, shift) : search(status.alerts, question), [status, question, isShift, shift])
  const states = useMemo(() => status ? countStates(search(status.alerts, { ...question, states: [] }), question.states) : [], [status, question])
  const asked = JSON.stringify(isShift ? [shift, [...folded]] : [question, sorting, group, [...folded]])
  const held = useRef<{ asked: string, items: Item[], since: number }>({ asked: '', items: [], since: 0 })
  const items = useMemo(() => {
    const isHeld = held.current.asked === asked && Date.now() - used.current < IN_USE && Date.now() - held.current.since < MAX_HELD
    return isHeld ? held.current.items : isShift ? arrangeShift(found, folded) : arrange(found, sorting, group, folded)
    // everything else is in it
    // eslint-disable-next-line
  }, [found, asked])
  useEffect(() => { if (held.current.items !== items) held.current = { asked, items, since: Date.now() } }, [asked, items])

  if (!status || !live) {
    return <main className="glow flex h-full items-center justify-center"><div className="solid max-w-xl rounded-xl p-4">
      <h1 className="sr-only">DashManage</h1>
      {problem ? <StateMessage kind="error" title="No connection to Nagstamon">{problem}</StateMessage> : <StateMessage kind="loading" title="Loading alerts" />}
    </div></main>
  }

  const change = (more: Partial<Question>) => setQuestion(before => ({ ...before, ...more }))
  const activate = (key: string, alert?: Alert) => {
    setActive(key)
    if (alert) {
      setLast(alert)
      feed.see(key)
    }
  }
  const run = (name: Action, keys: Iterable<string>) => {
    tell('')
    setOrder(makeOrder(name, keys, live))
  }
  const show = (alert: Alert) => {
    activate(getKey(alert), alert)
    setReveal({ key: getKey(alert) })
    if (isList) return panel.current?.focus()
    toPanel.current = true
    go('alerts')
  }
  const pause = () => {
    setFrozen(frozen ? null : live)
    used.current = 0
  }
  const chosen = last && (open.get(getKey(last)) ?? last)
  const chosenKey = last && getKey(last)
  const old = status.monitors.filter(monitor => !monitor.current)
  const waiting = frozen && compare(frozen.alerts, live.alerts)
  const unhandled = status.alerts.filter(alert => !alert.handled).length
  const news = [...memory.news.keys()].filter(key => open.has(key)).length
  const isFiltered = JSON.stringify(question) !== JSON.stringify(EVERYTHING)
  const nobody = status.alerts.filter(alert => alert.filters.includes('nobody')).length
  // for what changes the list of alerts
  const inAlerts = (method: () => void) => () => { go('alerts'); method() }
  const entries: Entry[] = [
    ...PAGES.map(({ id, name }) => ({ group: 'Pages', text: name, run: () => go(id) })),
    { group: 'View', text: frozen ? 'Resume the view' : 'Pause the view', run: pause },
    { group: 'View', text: 'Clear the search and all filters', run: inAlerts(() => setQuestion(EVERYTHING)) },
    { group: 'View', text: 'Only alerts which are not handled', run: inAlerts(() => change({ unhandled: true })) },
    ...Object.entries(FILTERS).map(([filter, text]) => ({ group: 'Show', text, run: inAlerts(() => change({ filter })) })),
    ...Object.entries(GROUPS).map(([key, text]) => ({ group: 'Group by', text, run: inAlerts(() => setGroup(key)) })),
    ...Object.entries(THEMES).map(([key, text]) => ({ group: 'Theme', text, run: () => setTheme(key as typeof theme) })),
    ...Object.entries(DENSITIES).map(([key, text]) => ({ group: 'Density', text, run: () => setDensity(key as Density) })),
  ]

  const notices = (problem || old.length > 0 || waiting) && <div className="flex max-h-28 shrink-0 flex-col gap-1 overflow-auto border-b border-line px-3.5 py-1.5">
    {problem && <StaleNotice>{problem} The list is from {getTime(status)}.</StaleNotice>}
    {waiting && <StaleNotice>Paused, this is the list from {getTime(status)}. Since then: {waiting.added} new, {waiting.changed} changed, {waiting.gone} over.</StaleNotice>}
    {old.map(monitor => <StaleNotice key={monitor.name}>{monitor.name}: {monitor.known ? 'not up to date, its alerts may have changed' : 'nothing is known yet'} - {monitor.source}</StaleNotice>)}
  </div>
  const monitors = status.monitors.map(({ name }) => name), numbers = isShift ? countShift(status.alerts) : null
  const toggle = (list: string[], name: string) => list.includes(name) ? list.filter(other => other !== name) : [...list, name]

  return <Frame tell={tell} go={go} refresh={refresh} version={version}><div className="glow grid h-full grid-cols-[196px_minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)] gap-2.5 p-2.5
    small:h-auto small:min-h-full small:grid-rows-[auto_1fr] max-lg:grid-cols-1 max-lg:grid-rows-[auto_auto_1fr]">
    <nav aria-label="Pages" className="glass row-span-2 flex flex-col gap-0.5 overflow-auto rounded-xl p-2.5 max-lg:row-span-1 max-lg:flex-row max-lg:items-center max-lg:overflow-x-auto">
      <span className="px-2.5 pt-0.5 pb-2.5 text-[15px] font-semibold max-lg:py-1">DashManage</span>
      {[...Map.groupBy(PAGES, ({ group }) => group)].map(([name, members]) => <div key={name} className="flex flex-col gap-0.5 max-lg:flex-row">
        <h2 className="px-2.5 pt-2.5 pb-0.5 text-[12.5px] text-muted max-lg:sr-only">{name}</h2>
        {members.map(({ id, name: text }) => {
          const Icon = ICONS[id], number = id === 'alerts' ? status.alerts.length : id === 'shift' ? nobody : 0
          return <a key={id} href={`#${id}`} aria-current={id === page ? 'page' : undefined} className="flex items-center gap-2.5 rounded-md px-2.5 py-1 whitespace-nowrap text-muted
            transition-colors hover:text-text aria-[current]:bg-selected aria-[current]:text-text"><Icon size={16} aria-hidden className="shrink-0" />{text}
            {number > 0 && <span title={id === 'shift' ? 'Nobody is responsible' : 'Open alerts'} className="ml-auto pl-1 text-[12.5px] tabular-nums">{number}</span>}</a>
        })}</div>)}
      <a href={`/#${page}`} className="mt-auto px-2.5 pt-3 pb-1 text-[13px] whitespace-nowrap text-muted underline underline-offset-2 hover:text-text max-lg:mt-0 max-lg:py-1">Former look</a>
    </nav>

    <header className="glass flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl px-4 py-2">
      <ConnectionStatus state={connection === 'live' && frozen ? 'paused' : connection} detail={<Age since={status.generated} />} />
      {(isList || page === 'dashboard' || frozen) && <Button aria-pressed={Boolean(frozen)} onClick={pause}>
        {frozen ? <Play size={14} aria-hidden /> : <Pause size={14} aria-hidden />}{frozen ? 'Resume' : 'Pause view'}</Button>}
      <Panel title="Monitors" trigger={<Button className={cn(old.length > 0 && 'text-warning')}>
        {status.monitors.length - old.length} of {status.monitors.length} monitors up to date</Button>}>
        <ul className="flex flex-col gap-2">{status.monitors.map(monitor => <li key={monitor.name}>
          <b className="font-semibold wrap-anywhere">{monitor.name}</b> <span className="text-muted">{monitor.type}</span>
          <p className={monitor.current ? 'text-muted' : 'text-warning'}>{monitor.current ? 'Up to date' : monitor.known ? 'Not up to date' : 'Nothing is known yet'}: {monitor.source}</p></li>)}
          {!status.monitors.length && <li className="text-muted">No monitor is enabled.</li>}</ul>
      </Panel>
      {news > 0 && <Button onClick={() => feed.see()} className="border-accent text-accent">{news} new or worse, mark as seen</Button>}
      <div className="ml-auto flex flex-wrap items-center gap-2">
        <Button onClick={() => setSearching(true)} aria-keyshortcuts="Control+K"><CommandIcon size={14} aria-hidden />Go to... <kbd className="font-sans text-[12px] text-muted">Ctrl+K</kbd></Button>
        <Panel title="View" trigger={<Button><SlidersHorizontal size={14} aria-hidden />View</Button>}>
          <div className="flex flex-col gap-3">
            <Choice label="Theme" value={theme} options={THEMES} onChange={event => setTheme(event.target.value as typeof theme)} />
            <Choice label="Density" value={density} options={DENSITIES} onChange={event => setDensity(event.target.value as Density)} />
            <Check checked={isReduced} onChange={event => setReduced(event.target.checked)}>Fewer effects</Check>
            <fieldset hidden={page !== 'alerts'} className="flex flex-col gap-1.5 border-t border-line pt-3"><legend className="sr-only">Columns</legend><span aria-hidden className="text-muted">Columns</span>
              {Object.entries(COLUMNS).map(([id, { name }]) => <Check key={id} checked={columns.includes(id)} disabled={FIXED.includes(id)}
                onChange={event => setColumns(Object.keys(COLUMNS).filter(other => other === id ? event.target.checked : columns.includes(other)))}>{name}</Check>)}
            </fieldset>
            <Button onClick={() => use(USUAL)}>Back to the defaults</Button>
            <p role="status" className={cn('text-[13px]', keeping ? 'text-warning' : 'text-muted')}>
              {keeping || 'Nagstamon keeps this, the order and the group for the next time. The search and the filters start empty.'}</p>
          </div>
        </Panel>
      </div>
    </header>

    <div className={cn('grid min-h-0 gap-2.5 max-lg:grid-cols-1', isList && 'grid-cols-[minmax(0,1fr)_304px]')}>
      <main ref={main} tabIndex={-1} className="solid flex min-h-0 min-w-0 flex-col overflow-hidden rounded-xl outline-none">
        {isList ? <>
        <h1 className="sr-only">{isShift ? 'Shift panel' : 'Alerts'}</h1>
        {numbers ? <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-3.5 py-2">
          <div role="group" aria-label="Stages" className="flex flex-wrap gap-1.5">{status.stages.map(([stage, name]) => <Button key={stage} aria-pressed={shift.stages.includes(stage)} className="gap-1.5 px-2"
            onClick={() => setShift({ ...shift, stages: toggle(shift.stages, stage) })}>{name}<b className="font-semibold tabular-nums">{numbers.get(stage) ?? 0}</b></Button>)}</div>
          <div role="group" aria-label="Filters" className="flex flex-wrap gap-1.5">{SHIFT_FILTERS.map(([filter, name]) => <Button key={filter} aria-pressed={shift.filters.includes(filter)} className="gap-1.5 px-2"
            onClick={() => setShift({ ...shift, filters: toggle(shift.filters, filter) })}>{name}<b className="font-semibold tabular-nums">{numbers.get(filter) ?? 0}</b></Button>)}</div>
        </div> : <>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-3.5 py-2">
          <Kpi value={status.alerts.length} label="open" /><Kpi value={unhandled} label="not handled" />
          <div role="group" aria-label="States" className="flex flex-wrap gap-1.5">
            {states.map(([name, number]) => <Button key={name} aria-pressed={question.states.includes(name)} className="gap-1.5 px-2"
              onClick={() => change({ states: question.states.includes(name) ? question.states.filter(other => other !== name) : [...question.states, name] })}>
              <SeverityMark severity={getSeverity(name)} />{name}<b className="font-semibold tabular-nums">{number}</b></Button>)}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-3.5 py-2">
          <label className="flex h-7 w-60 items-center gap-2 rounded-md border border-control bg-raised px-2 focus-within:outline-2 focus-within:outline-accent">
            <Search size={14} aria-hidden className="text-muted" />
            <input type="search" aria-label="Search alerts" placeholder="Host, service, text" value={question.words} onChange={event => change({ words: event.target.value })}
              className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted" /></label>
          <Choice label="Monitor" value={question.monitor} onChange={event => change({ monitor: event.target.value })}
            options={Object.fromEntries([['', 'All'], ...status.monitors.map(({ name }) => [name, name] as const)])} />
          <Choice label="Show" value={question.filter} options={FILTERS} onChange={event => change({ filter: event.target.value })} />
          <Choice label="Group" value={group} options={GROUPS} onChange={event => { setGroup(event.target.value); setFolded(new Set()) }} />
          <Check checked={question.unhandled} onChange={event => change({ unhandled: event.target.checked })}>Only not handled</Check>
          {isFiltered && <Button look="quiet" onClick={() => setQuestion(EVERYTHING)}><X size={14} aria-hidden />Clear</Button>}
        </div>
        </>}
        {notices}
        <AlertTable items={items} open={open} news={memory.news} stages={new Map(status.stages)} columns={isShift ? SHIFT_COLUMNS : columns} density={density} sorting={isShift ? NO_SORTING : sorting} onSort={isShift ? undefined : setSorting}
          onFold={key => setFolded(before => { const after = new Set(before); if (!after.delete(key)) after.add(key); return after })}
          active={active} onActivate={activate} selected={selected} question={asked} reveal={reveal}
          onSelect={(keys, on) => setSelected(before => { const after = new Set(before); for (const key of keys) if (on) after.add(key); else after.delete(key); return after })}
          onUse={() => { used.current = Date.now() }} onEnter={() => panel.current?.focus()}>
          {status.alerts.length ? <StateMessage kind="empty" title="No alert fits">Nothing fits to the search and the filters.</StateMessage>
            : old.length || !status.monitors.length ? <StateMessage kind="error" title="No alert is known">Not every monitor answers, so this does not mean that everything is fine.</StateMessage>
              : <StateMessage kind="done" title="No alert is open">All monitors are up to date.</StateMessage>}
        </AlertTable>
        {/* below the table: above it every line would move away from the mouse */}
        {selected.size > 0 && <div role="group" aria-label="Selected alerts" className="flex flex-wrap items-center gap-3 border-t border-line bg-selected px-3.5 py-1.5">
          <b className="font-semibold tabular-nums">{selected.size} selected</b><Actions run={name => run(name, selected)} />
          <Button look="quiet" onClick={() => setSelected(new Set())}>Select none</Button></div>}
        <p className="border-t border-line px-3.5 py-1 text-[13px] text-muted">
          {found.length === status.alerts.length ? '' : `${found.length} of `}{status.alerts.length} alerts{status.hidden > 0 && `, ${status.hidden} more hidden by triage rules`}.
          Snoozed ones and those hidden by the filters of Nagstamon are not counted.</p>
        </> : notices}
        {page === 'dashboard' && <DashboardPage status={status} />}
        {page in LISTINGS && <ListingPage key={page} page={page} />}
        {page === 'nagstamon' && <MorePage entries={status.entries} />}
        {KEPT.filter(id => visited.has(id)).map(id => <div key={id} hidden={id !== page} className="flex min-h-0 flex-1 flex-col">
          {id === 'history' ? <HistoryPage monitors={monitors} isShown={id === page} /> : id === 'reports' ? <ReportsPage monitors={monitors} isShown={id === page} />
            : <SettingsPage isShown={id === page} />}</div>)}
      </main>
      {isList && <Details ref={panel} alert={chosen} status={status} isOpen={chosenKey !== null && liveKeys.has(chosenKey)} isListed={items.some(item => item.key === chosenKey)}
        run={name => run(name, [chosenKey!])} />}
    </div>

    <p role="status" className="sr-only">{told}</p>
    <div role="status" className="fixed bottom-4 left-1/2 z-30 -translate-x-1/2">
      {note.text && <div className={cn('flex max-w-[90vw] items-center gap-3 rounded-lg border bg-raised px-4 py-2 text-text wrap-anywhere', note.isProblem ? 'border-critical' : 'border-line')}>
        {note.isProblem && <CircleAlert size={16} aria-hidden className="shrink-0 text-critical" />}{note.text}
        <Button look="quiet" aria-label="Close the message" className="px-1.5" onClick={() => tell('')}><X size={14} aria-hidden /></Button></div>}
    </div>
    {order && <ActionDialog order={order} status={live} send={post} onClose={() => setOrder(null)}
      onDone={text => { setOrder(null); setSelected(new Set()); tell(frozen ? `${text} The view is paused.` : text); refresh() }} />}
    {isSearching && <Palette alerts={status.alerts} entries={entries} onAlert={show} onClose={() => setSearching(false)} />}
  </div></Frame>
}
