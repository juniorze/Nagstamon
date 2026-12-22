import { useRef, useState, type ComponentProps, type FormEvent, type ReactNode } from 'react'
import { Dialog } from 'radix-ui'
import { X } from 'lucide-react'
import { ACTIONS, getPossible, isCommand, MAX_TARGETS, sendCommands, type Action, type Send } from '../commands.ts'
import { getKey, getName, type Alert, type Status } from '../model.ts'
import { Button, Check, useFocusBack } from './ui.tsx'

const MAX_LISTED = 12
const INPUT = 'mt-1 block w-full rounded-md border border-control bg-surface px-2.5 py-1.5 text-text'

function Field({ label, ...more }: ComponentProps<'input'> & { label: string }) {
  return <label className="block text-muted">{label}<input {...more} className={INPUT} /></label>
}
function Select({ label, options, ...more }: ComponentProps<'select'> & { label: string, options: readonly (readonly [string, string])[] }) {
  return <label className="block text-muted">{label}
    <select {...more} className={INPUT}>{options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
}
function Time({ hours, minutes, max }: { hours: number, minutes: number, max: number }) {
  return <div className="grid grid-cols-2 gap-3">
    <Field label={max === 168 ? 'Hours, up to 7 days' : 'Hours from now on'} name="hours" type="number" min={0} max={max} required defaultValue={hours} />
    <Field label="Minutes" name="minutes" type="number" min={0} max={59} required defaultValue={minutes} /></div>
}

function Fields({ name, alerts, status }: { name: Action, alerts: Alert[], status: Status }): ReactNode {
  const { defaults, stages, user } = status, only = alerts.length === 1 ? alerts[0] : undefined
  switch (name) {
    case 'acknowledge': return <>
      <Field label="Comment" name="comment" maxLength={1000} defaultValue={String(defaults.acknowledge_comment ?? '')} />
      <Check name="sticky" defaultChecked={defaults.acknowledge_sticky === true}>Sticky, until it is solved</Check>
      <Check name="notify" defaultChecked={defaults.acknowledge_notify === true}>Send notification</Check>
      <Check name="persistent" defaultChecked={defaults.acknowledge_persistent === true}>Persistent comment</Check></>
    case 'downtime': return <>
      <Field label="Comment" name="comment" maxLength={1000} defaultValue={String(defaults.downtime_comment ?? '')} />
      <Time hours={Number(defaults.downtime_hours ?? 2)} minutes={Number(defaults.downtime_minutes ?? 0)} max={8760} /></>
    case 'responsible': return <Field label="Name" name="value" maxLength={100} defaultValue={only ? only.responsible : user} />
    case 'stage': return <Select label="Stage" name="value" options={stages} defaultValue={alerts[0]?.stage} />
    case 'pin': return <Select label="Pinned" name="value" options={[['yes', 'yes, at the top'], ['no', 'no']]} />
    case 'rule_out': return <>
      <Field label="Hypothesis, what it is not" name="value" maxLength={300} required />
      <Field label="How it was ruled out, optional" name="reason" maxLength={300} /></>
    case 'priority': return <>
      <Select label="Priority" name="value" options={[['automatic', 'by the rules'], ...[1, 2, 3, 4, 5].map(number => [`P${number}`, `P${number}`] as const)]} />
      <Field label="Reason, needed for an adjusted one" name="reason" maxLength={300} /></>
    case 'snooze': return <><Time hours={1} minutes={0} max={168} /><Field label="Reason" name="reason" maxLength={300} /></>
    default: return null
  }
}

function readFields(form: HTMLFormElement) {
  return Object.fromEntries([...form.elements].filter(field => field instanceof HTMLInputElement || field instanceof HTMLSelectElement)
    .map(field => [field.name, field.type === 'checkbox' ? (field as HTMLInputElement).checked : field.type === 'number' ? Number(field.value) : field.value]))
}

export type Order = { name: Action, alerts: Alert[], gone: number }
type Props = { order: Order, status: Status, send: Send, onDone: (text: string) => void, onClose: () => void }

/** The alerts are the ones which were chosen when it was opened, whatever happens in the list meanwhile. */
export function ActionDialog({ order, status, send, onDone, onClose }: Props) {
  // neither changes while the dialog is open, a new answer must not touch what was typed
  const [{ name, alerts, gone, known }] = useState({ ...order, known: status })
  const [title, text] = ACTIONS[name]
  const [possible] = useState(() => getPossible(name, alerts, known.monitors))
  const [progress, setProgress] = useState('')
  const [problems, setProblems] = useState<string[] | null>(null)
  const sending = useRef(false)
  const without = alerts.length - possible.length
  const refusal = !possible.length ? 'There is nothing to do.' : possible.length > MAX_TARGETS ? `At most ${MAX_TARGETS} at once.` : ''
  const isOver = problems !== null

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (sending.current || isOver) return
    sending.current = true
    const values = readFields(event.currentTarget)
    setProgress('Sending...')
    if (isCommand(name)) {
      const outcome = await sendCommands(name, possible, values, send, setProgress)
      if (outcome.problems.length) {
        setProgress(`${outcome.done} sent, ${outcome.problems.length} not:`)
        setProblems(outcome.problems)
      } else onDone(`${title}: sent for ${outcome.done}. It is seen here after the next refresh of the monitor.`)
    } else {
      try {
        await send('/api/do', {
          do: name, value: values.value ?? '', reason: values.reason, minutes: (Number(values.hours) || 0) * 60 + (Number(values.minutes) || 0),
          alerts: possible.map(alert => [alert.monitor, alert.host, alert.service]),
        })
        onDone(`${title}: done for ${possible.length}.`)
      } catch (error) {
        setProgress(error instanceof TypeError ? 'Nagstamon does not answer.' : (error as Error).message)
        setProblems([])
      }
    }
    sending.current = false
  }

  // nothing gets lost by a wrong key while something is on its way
  const close = () => { if (!sending.current) onClose() }
  const targets = problems?.length ? problems : possible.map(getName)
  const giveFocusBack = useFocusBack()
  return <Dialog.Root open onOpenChange={open => { if (!open) close() }}>
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-40 bg-background/70" />
      <Dialog.Content onCloseAutoFocus={giveFocusBack} className="fixed top-1/2 left-1/2 z-50 max-h-[90vh] w-[min(30rem,92vw)] -translate-1/2 overflow-auto rounded-xl border border-line
        bg-raised p-5 text-text">
        <Dialog.Title className="pr-10 text-[17px] font-semibold">{title}</Dialog.Title>
        <Dialog.Description className="mt-1 text-muted">{text}{without > 0 && ` ${without} left out, their monitor does not offer it.`}
          {gone > 0 && ` ${gone} left out, no longer open.`}</Dialog.Description>
        <form onSubmit={submit} className="mt-4 flex flex-col gap-3">
          {!refusal && !isOver && <Fields name={name} alerts={possible} status={known} />}
          {isOver && <p role="alert" className="text-warning">{progress}</p>}
          <ul className="max-h-60 overflow-auto rounded-md border border-line bg-surface px-3 py-2 wrap-anywhere">
            {(isOver ? targets : targets.slice(0, MAX_LISTED)).map((target, index) => <li key={index}>{target}</li>)}
            {!isOver && targets.length > MAX_LISTED && <li className="text-muted">and {targets.length - MAX_LISTED} more</li>}
            {!targets.length && <li className="text-muted">No alert</li>}
          </ul>
          {refusal && <p className="text-warning">{refusal}</p>}
          <div className="mt-2 flex items-center justify-end gap-2">
            {!isOver && <span role="status" className="mr-auto text-muted">{progress}</span>}
            <Button onClick={close} disabled={!isOver && progress !== ''}>{isOver || refusal ? 'Close' : 'Cancel'}</Button>
            {!isOver && !refusal && <Button type="submit" look="primary" disabled={progress !== ''}>{possible.length > 1 ? `${title} (${possible.length})` : title}</Button>}
          </div>
        </form>
        {/* the last one, so the dialog begins with its first field */}
        <Button look="quiet" aria-label="Close" onClick={close} className="absolute top-4 right-4 px-1.5"><X size={16} aria-hidden /></Button>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}

/** What was chosen may be over meanwhile, also behind a paused view. */
export function makeOrder(name: Action, keys: Iterable<string>, live: Status): Order {
  const wanted = new Set(keys), alerts = live.alerts.filter(alert => wanted.has(getKey(alert)))
  return { name, alerts, gone: wanted.size - alerts.length }
}
