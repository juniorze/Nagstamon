import { useEffect, useRef, useState, type FormEvent } from 'react'
import { explain, sendConfirmed } from '../api.ts'
import { Fields } from '../components/fields.tsx'
import { Button } from '../components/ui.tsx'
import { post, read } from '../feed.ts'
import { change, type Changes, type Entry } from '../fields.ts'
import { fits } from '../model.ts'
import { useTools } from '../tools.ts'
import { PageLayout } from './layout.tsx'

type Tab = { title: string, entries: Entry[], only: string[] }
const ELSEWHERE = { Servers: ['Monitors', 'monitors'], Actions: ['Custom actions', 'actions'] } as const

export function SettingsPage({ isShown }: { isShown: boolean }) {
  const { tell, confirm, showDetails, openEntry, go, refresh } = useTools()
  const [tabs, setTabs] = useState<Tab[] | null>(null), [at, setAt] = useState(0), [words, setWords] = useState('')
  const [changes, setChanges] = useState<Changes>({}), [problem, setProblem] = useState(''), [isBusy, setBusy] = useState(false)
  // another one when the fields have to show other values than those typed into them
  const [version, setVersion] = useState(0)
  const count = Object.keys(changes).length, reading = useRef(0)

  async function load() {
    const own = ++reading.current
    try {
      const answer = await read<{ tabs: Tab[] }>('/api/settings')
      if (own !== reading.current) return
      setTabs(answer.tabs)
      setChanges({})
      setVersion(before => before + 1)
      setProblem('')
    } catch (error) {
      if (own === reading.current) setProblem(`The settings could not be read: ${explain(error)}`)
    }
  }
  // what is not saved yet stays when somebody only looks at another page
  useEffect(() => {
    if (isShown && !count) void load()
    // eslint-disable-next-line
  }, [isShown])
  useEffect(() => {
    if (!count) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    addEventListener('beforeunload', warn)
    return () => removeEventListener('beforeunload', warn)
  }, [count])

  async function save(event: FormEvent) {
    event.preventDefault()
    if (isBusy || !count) return
    setBusy(true)
    try {
      const answer = await sendConfirmed('/api/settings', { values: changes }, confirm)
      if (answer) {
        await load()
        tell(`Saved. ${answer.note ?? ''}`)
        refresh()
      }
    } catch (error) {
      tell(`Nothing was saved. ${explain(error)}`, true)
    }
    setBusy(false)
  }
  async function press(entry: Entry) {
    if (entry.do === 'test' && count) return tell('Save the settings first, the stored ones are used.', true)
    if (entry.confirm && !await confirm(entry.confirm)) return
    const value = String(entry.value)
    if (entry.do === 'entry') return openEntry(value, entry.label)
    if (entry.do === 'test') tell('Asking...')
    try {
      const answer = await post(entry.do === 'test' ? '/api/test' : '/api/do', entry.do === 'test' ? { kind: value } : { do: value })
      tell('')
      showDetails({ title: entry.label, values: [], text: String(answer.text ?? `${entry.label}: done.`), buttons: [] })
    } catch (error) {
      tell(explain(error), true)
    }
  }
  function restore(entries: Entry[]) {
    setChanges(before => entries.reduce((after, entry) => change(after, entries, entry, entry.default), before))
    setVersion(version + 1)
  }

  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean), tab = tabs?.[at]
  const shown = !tabs ? [] : wanted.length ? tabs.map(one => ({ ...one, entries: one.entries.filter(entry =>
    fits([one.title, entry.group ?? '', entry.label, entry.help ?? '', entry.kind === 'info' ? String(entry.value) : ''], wanted)) })).filter(one => one.entries.length) : [tab!]
  const known = wanted.length ? [] : tab?.entries.filter(entry => entry.default !== undefined) ?? []
  const elsewhere = wanted.length ? undefined : ELSEWHERE[tab?.title as keyof typeof ELSEWHERE]
  return <form onSubmit={save} className="flex min-h-0 flex-1 flex-col">
    <PageLayout title="Settings" problem={problem} note={tabs || problem ? 'Passwords, keys and tokens can be set, but are never shown.' : 'Reading...'} bar={<>
      <input type="search" aria-label="Search the settings" placeholder="Search all settings" value={words} onChange={event => setWords(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter') event.preventDefault() }} className="h-7 w-60 rounded-md border border-control bg-raised px-2 placeholder:text-muted" />
      <div role="group" aria-label="Parts of the settings" className="flex w-full flex-wrap gap-1.5">{tabs?.map(({ title, entries }, index) =>
        <Button key={title} aria-pressed={!wanted.length && index === at} onClick={() => { setAt(index); setWords('') }}>{title}
          {entries.some(entry => entry.name in changes) && <span role="img" aria-label="not saved" className="size-1.5 rounded-full bg-accent" />}</Button>)}</div></>}>
      {(elsewhere || known.length > 0 || !wanted.length && tab && tab.only.length > 0) && <div className="flex flex-wrap items-center gap-2">
        {elsewhere && <Button onClick={() => go(elsewhere[1])}>{elsewhere[0]}</Button>}
        {known.length > 0 && <Button onClick={() => restore(known)}>Restore defaults</Button>}
        {tab!.only.length > 0 && <><Button onClick={() => openEntry(`settings ${at}`, 'Settings')}>Open the window</Button>
          <span className="text-muted">Only there, because it starts programs or needs files of this computer: {tab!.only.join(', ')}.</span></>}</div>}
      {shown.map(({ title, entries }) => <section key={`${title} ${version}`}>{wanted.length > 0 && <h2 className="mb-1.5 text-[15px] font-semibold">{title}</h2>}
        <Fields entries={entries} all={tabs!.find(one => one.title === title)!.entries} changes={changes} onButton={press}
          onChange={(entry, value) => setChanges(before => change(before, tabs!.find(one => one.title === title)!.entries, entry, value))} /></section>)}
      {tabs && !shown.length && <p className="text-muted">No setting fits to it.</p>}
    </PageLayout>
    <div className="flex items-center gap-2 border-t border-line px-4 py-2.5"><Button type="submit" look="primary" disabled={!count || isBusy}>Save</Button>
      <Button disabled={!count || isBusy} onClick={() => { setChanges({}); setVersion(version + 1) }}>Undo changes</Button>
      <span role="status" className="text-muted">{count > 0 && `${count} not saved`}</span></div>
  </form>
}
