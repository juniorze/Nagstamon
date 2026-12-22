import { useId, useRef, useState, type ComponentProps, type ReactNode } from 'react'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { copyText } from '../api.ts'
import { getShown, isNeeded, makeLine, move, type Changes, type Column, type Entry, type Line } from '../fields.ts'
import { useTools } from '../tools.ts'
import { Button, cn, IconButton } from './ui.tsx'

const INPUT = 'w-full rounded-md border border-control bg-surface px-2.5 py-1 text-text placeholder:text-muted'
const TYPES: Record<string, string> = { number: 'number', color: 'color', secret: 'password', time: 'time', datetime: 'datetime-local' }
type Change = (value: unknown) => void

/** They keep what is typed by themselves, whoever puts another value into them gives them another key. */
function Input({ entry, value, onChange, ...more }: { entry: Omit<Entry, 'value'> | Column, value: unknown, onChange: Change } & Omit<ComponentProps<'input'>, 'value' | 'onChange'>) {
  const { kind } = entry, common = { 'aria-label': more['aria-label'], 'aria-describedby': more['aria-describedby'], id: more.id }
  if (kind === 'check' || kind === 'radio') {
    return <input {...more} type={kind === 'check' ? 'checkbox' : 'radio'} checked={value === true} onChange={event => onChange(event.target.checked)} className="mt-0.5 size-4 shrink-0 accent-accent" />
  }
  if (kind === 'choice') {
    return <select {...common} defaultValue={String(value ?? '')} onChange={event => onChange(event.target.value)} className={INPUT}>
      {/* also one which is not offered anymore, the first one would look as if it was chosen */}
      {!entry.choices?.some(([key]) => key === String(value ?? '')) && <option value={String(value ?? '')}>{String(value ?? '')}</option>}
      {entry.choices?.map(([key, text]) => <option key={key} value={key}>{text}</option>)}</select>
  }
  if (kind === 'lines') return <textarea {...common} rows={4} placeholder={entry.hint} defaultValue={String(value ?? '')} onChange={event => onChange(event.target.value)} className={INPUT} />
  return <input {...more} type={TYPES[kind] ?? 'text'} placeholder={entry.hint} defaultValue={String(value ?? '')} step={kind === 'datetime' ? 1 : undefined}
    {...kind === 'number' && { min: entry.min ?? 0, max: entry.max ?? 1e9, required: true }} className={cn(INPUT, kind === 'color' && 'h-8 max-w-24 p-1')}
    onChange={({ target: { value: text } }) => onChange(kind === 'number' ? Number(text) : kind === 'datetime' && text.length === 16 ? `${text}:00` : text)} />
}

/** It is never known here, only whether there is one. Without a value it stays as it is, an empty one removes it. */
function Secret({ entry, value, onChange }: FieldProps) {
  const { tell } = useTools(), id = useId()
  const [version, setVersion] = useState(0)
  const set = (text: string) => { onChange(text); setVersion(version + 1) }
  const hint = value === '' ? 'will be removed' : entry.stored ? 'stored, type to replace it' : entry.hint
  return <div><label htmlFor={id} title={entry.help} className="mb-1 block text-muted">{entry.label}</label>
    <div className="flex gap-2">
      <Input key={version} id={id} entry={{ ...entry, hint }} value={value} onChange={text => onChange(text || undefined)} autoComplete="new-password" />
      {entry.generate && <Button onClick={async () => {
        const secret = [...crypto.getRandomValues(new Uint8Array(32))].map(byte => byte.toString(16).padStart(2, '0')).join('')
        set(secret)
        tell(`${await copyText(secret, `${entry.label} was`)} It works after saving.`)
      }}>New, copied</Button>}
      {entry.stored && <Button onClick={() => set('')}>Remove</Button>}
    </div></div>
}

function Moves({ index, count, onMove }: { index: number, count: number, onMove: (step: number) => void }) {
  return <span className="inline-flex gap-1">
    <IconButton name="Move up" disabled={index === 0} onClick={() => onMove(-1)}><ArrowUp size={14} aria-hidden /></IconButton>
    <IconButton name="Move down" disabled={index === count - 1} onClick={() => onMove(1)}><ArrowDown size={14} aria-hidden /></IconButton></span>
}

function Order({ entry, value, onChange }: FieldProps) {
  const items = value as [string, boolean][]
  return <fieldset><legend className="mb-1 text-muted">{entry.label}</legend>
    <ul className="flex flex-col gap-1">{items.map(([key, isOn], index) => <li key={key} className="flex items-center gap-3">
      <Moves index={index} count={items.length} onMove={step => onChange(move(items, index, step))} />
      <label className="flex items-center gap-2"><input type="checkbox" checked={isOn} className="size-4 accent-accent"
        onChange={event => onChange(items.map((item, other) => other === index ? [key, event.target.checked] : item))} />{entry.titles?.[key] ?? key}</label></li>)}</ul></fieldset>
}

function Rows({ entry, value, onChange }: FieldProps) {
  const lines = value as Line[], columns = entry.columns ?? [], box = useRef<HTMLTableSectionElement>(null)
  // another one whenever lines take other places, so every field shows its own value
  const [version, setVersion] = useState(0)
  const put = (after: Line[]) => { onChange(after); setVersion(version + 1) }
  return <fieldset className="min-w-0"><legend className="mb-1 text-muted">{entry.label}</legend>
    <div className="relative overflow-x-auto"><table className="w-full text-left">
      <thead><tr className="text-[12.5px] text-muted">{columns.map(({ name, label }) => <th key={name} className="py-1 pr-2 font-normal">{label}</th>)}
        {!entry.closed && <th><span className="sr-only">Change the line</span></th>}</tr></thead>
      <tbody ref={box}>{lines.map((line, index) => <tr key={`${version} ${index}`}>
        {columns.map(column => <td key={column.name} className="min-w-28 py-1 pr-2 align-top">{column.fixed ? String(line[column.name] ?? '')
          : <Input entry={column} value={line[column.name]} aria-label={`${column.label}, line ${index + 1}`}
            onChange={text => onChange(lines.map((other, at) => at === index ? { ...other, [column.name]: text } : other))} />}</td>)}
        {!entry.closed && <td className="w-px py-1 whitespace-nowrap"><span className="inline-flex gap-1">
          {entry.ordered && <Moves index={index} count={lines.length} onMove={step => put(move(lines, index, step))} />}
          <Button aria-label={`Remove line ${index + 1}`} onClick={() => put(lines.filter((_, at) => at !== index))}>Remove</Button></span></td>}</tr>)}</tbody></table></div>
    {!lines.length && <p className="py-1 text-muted">No line.</p>}
    {!entry.closed && <Button className="mt-1" disabled={lines.length >= (entry.limit ?? Infinity)} onClick={() => {
      put([...lines, makeLine(columns)])
      setTimeout(() => box.current?.lastElementChild?.querySelector<HTMLElement>('input, select')?.focus())
    }}>Add line</Button>}</fieldset>
}

function Snippets({ entry }: { entry: Entry }) {
  const { tell } = useTools(), texts = entry.value as Record<string, string>
  const [name, setName] = useState(Object.keys(texts)[0] ?? '')
  return <div className="min-w-0"><div className="flex flex-wrap items-center gap-2">
    <label className="inline-flex items-center gap-2 text-muted">{entry.label}<select value={name} onChange={event => setName(event.target.value)} className="h-7 rounded-md border border-control bg-surface px-1.5 text-text">
      {Object.keys(texts).map(key => <option key={key}>{key}</option>)}</select></label>
    <Button onClick={async () => tell(await copyText(texts[name] ?? '', 'It was'))}>Copy</Button></div>
    <pre className="solid mt-2 max-h-72 overflow-auto rounded-md p-3 font-mono text-[13px] whitespace-pre-wrap wrap-anywhere">{texts[name]}</pre></div>
}

type FieldProps = { entry: Entry, value: unknown, onChange: Change }

function Field({ entry, value, onChange, onButton }: FieldProps & { onButton: (entry: Entry) => void }): ReactNode {
  const { kind } = entry, props = { entry, value, onChange }, title = entry.label + (entry.unit ? ` (${entry.unit})` : '')
  switch (kind) {
    case 'info': return <p className="whitespace-pre-line text-muted wrap-anywhere">{entry.label ? `${entry.label}: ` : ''}{String(entry.value)}</p>
    case 'button': return <div><Button onClick={() => onButton(entry)}>{entry.label}</Button></div>
    case 'snippets': return <Snippets entry={entry} />
    case 'secret': return <Secret {...props} />
    case 'order': return <Order {...props} />
    case 'rows': return <Rows {...props} />
    case 'check': case 'radio': return <label title={entry.help} className="flex items-start gap-2"><Input {...props} name={entry.set} /><span>{title}</span></label>
    default: return <label title={entry.help} className="block"><span className="mb-1 block text-muted">{title}</span><Input {...props} /></label>
  }
}

const WIDE = new Set(['rows', 'lines', 'snippets', 'order'])
type Props = { entries: Entry[], all?: Entry[], changes: Changes, onChange: (entry: Entry, value: unknown) => void, onButton: (entry: Entry) => void }

/** In boxes with the name of their group. What is not needed is only hidden, so nothing typed gets lost. */
export function Fields({ entries, all = entries, changes, onChange, onButton }: Props) {
  return <div className="grid items-start gap-3 xl:grid-cols-2">{[...Map.groupBy(entries, entry => entry.group ?? '')].map(([group, members]) => {
    const needed = members.filter(entry => isNeeded(entry, all, changes))
    return <fieldset key={group} hidden={!needed.length} className={cn('min-w-0 rounded-lg border border-line px-3.5 pt-2 pb-3', members.some(entry => WIDE.has(entry.kind)) && 'xl:col-span-2')}>
      {group && <legend className="px-1.5 font-semibold">{group}</legend>}
      <div className="flex flex-col gap-2.5">{members.map((entry, index) => <div key={entry.name || index} hidden={!needed.includes(entry)} className="min-w-0">
        <Field entry={entry} value={getShown(changes, entry, all)} onChange={value => onChange(entry, value)} onButton={onButton} /></div>)}</div>
    </fieldset>
  })}</div>
}
