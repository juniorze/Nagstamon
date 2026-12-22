import { useEffect, useState, type Ref } from 'react'
import { explain } from '../api.ts'
import type { Action } from '../commands.ts'
import { read } from '../feed.ts'
import { getKey, type Alert, type Status } from '../model.ts'
import { useTools } from '../tools.ts'
import { Actions } from './actions.tsx'
import { StaleNotice, StateMessage, StatusBadge } from './status.tsx'

type Props = { alert: Alert | null, status: Status, isOpen: boolean, isListed: boolean, run: (name: Action) => void, ref: Ref<HTMLElement> }

type Known = { now: string[], before: string[] }

/** Where it may come from and what was ruled out: the history knows it, the list of alerts does not. */
function Evidence({ alert }: { alert: Alert }) {
  const { version } = useTools()
  const [known, setKnown] = useState<Known | null>(null), [problem, setProblem] = useState('')
  const { monitor, host, service, status } = alert
  useEffect(() => {
    let isCurrent = true
    read<Known>(`/api/evidence?${new URLSearchParams({ monitor, host, service })}`).then(
      answer => { if (isCurrent) { setKnown(answer); setProblem('') } }, error => { if (isCurrent) setProblem(explain(error)) })
    return () => { isCurrent = false }
  }, [monitor, host, service, status, version])
  if (problem) return <p className="mt-4 text-muted">The history could not be read: {problem}</p>
  return ([['Origin and ruled out', known?.now], ['When it was there before', known?.before]] as const).map(([title, lines]) => !!lines?.length &&
    <section key={title} className="mt-4"><h3 className="font-semibold">{title}</h3>
      <ul className="mt-1 flex flex-col gap-1">{lines.map((line, index) => <li key={index} className="wrap-anywhere">{line}</li>)}</ul></section>)
}

export function Details({ alert, status, isOpen, isListed, run, ref }: Props) {
  const source = status.monitors.find(monitor => monitor.name === alert?.monitor)
  const stage = status.stages.find(([key]) => key === alert?.stage)?.[1]
  return <aside ref={ref} tabIndex={-1} aria-label="Selected alert" className="glass min-h-0 overflow-auto rounded-xl p-4">
    {!alert ? <StateMessage kind="empty" title="No alert selected">Choose one in the list.</StateMessage> : <>
      <StatusBadge status={alert.status} handled={alert.handled} />
      <h2 className="mt-0.5 text-[17px] font-semibold wrap-anywhere">{alert.host}</h2>
      {alert.service && <p className="wrap-anywhere">{alert.service}</p>}
      {!isOpen ? <p className="mt-2 text-muted">No longer open. This is what was known last.</p>
        : !isListed && <p className="mt-2 text-muted">Not in the list, because of the search, the filters or a closed group.</p>}
      {source && !source.current && <div className="mt-2"><StaleNotice>{source.name} is not up to date, so this may be over or worse by now.</StaleNotice></div>}
      <p className="solid my-3 rounded-md px-3 py-2 font-mono text-[13px] whitespace-pre-wrap wrap-anywhere">{alert.info || 'The monitor tells no text.'}</p>
      {isOpen && <Actions primary run={run} />}
      <dl className="mt-4 grid grid-cols-[92px_1fr] gap-x-3 gap-y-1.5">
        {([['Monitor', alert.monitor], ['Source', source?.source], ['Priority', `P${alert.priority}`], ['Duration', alert.duration], ['Last check', alert.last_check],
          ['Attempt', alert.attempt], ['Handled', alert.handled ? 'Yes, acknowledged or in downtime' : 'No'], ['Stage', stage],
          ['Responsible', alert.responsible || 'Nobody'], ['SLA', alert.sla], ['Tickets', alert.tickets.join(', ')],
          ['Incident', alert.incident === null ? '' : String(alert.incident)], ['Comment', alert.comment]] as const).filter(([, value]) => value).map(([name, value]) =>
          <div key={name} className="contents"><dt className="text-muted">{name}</dt><dd className="wrap-anywhere">{value}</dd></div>)}
      </dl>
      <Evidence key={getKey(alert)} alert={alert} /></>}
  </aside>
}
