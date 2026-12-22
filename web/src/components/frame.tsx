import { useId, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { copyText, explain, saveFile, sendConfirmed, type Answer } from '../api.ts'
import { post, read } from '../feed.ts'
import { change, type Changes, type Entry } from '../fields.ts'
import { ToolsContext, type Details, type RowButton, type Tools } from '../tools.ts'
import { Fields } from './fields.tsx'
import { Button, Modal } from './ui.tsx'

type Form = { title: string, note: string, fields: Entry[], kind: string, id: unknown, copy: boolean }
type Question = { text: string, answer: (isFine: boolean) => void }

async function finish(answer: Answer, text: string) {
  return [text, answer.note, answer.copy && await copyText(answer.copy, 'The message was'), answer.file && saveFile(answer.file)].filter(Boolean).join(' ')
}

function FormDialog({ form, tools, onClose }: { form: Form, tools: Tools, onClose: () => void }) {
  const [changes, setChanges] = useState<Changes>({}), [problem, setProblem] = useState(''), [isBusy, setBusy] = useState(false)
  const id = useId(), busy = useRef(false)
  async function save(event: FormEvent) {
    event.preventDefault()
    if (busy.current) return
    busy.current = true
    setBusy(true)
    setProblem('')
    try {
      const answer = await sendConfirmed('/api/form', { kind: form.kind, id: form.id, copy: form.copy, values: changes }, tools.confirm)
      if (answer) {
        onClose()
        tools.tell(await finish(answer, `${form.title}: saved.`))
        tools.refresh()
      }
    } catch (error) {
      setProblem(`Nothing was saved. ${explain(error)}`)
    }
    busy.current = false
    setBusy(false)
  }
  const close = async () => { if (!busy.current && (!Object.keys(changes).length || await tools.confirm('Forget what you have changed?'))) onClose() }
  return <Modal wide title={form.title} note={form.note} onClose={close} footer={<>
    <span role="alert" className="mr-auto text-critical wrap-anywhere">{problem}</span>
    <Button disabled={isBusy} onClick={close}>Cancel</Button><Button type="submit" form={id} look="primary" disabled={isBusy}>Save</Button></>}>
    <form id={id} onSubmit={save}><Fields entries={form.fields} changes={changes} onButton={() => {}}
      onChange={(entry, value) => setChanges(before => change(before, form.fields, entry, value))} /></form>
  </Modal>
}

function DetailsDialog({ details, onClose }: { details: Details, onClose: () => void }) {
  return <Modal wide title={details.title} onClose={onClose} footer={details.buttons.length > 0 && <div className="mr-auto flex flex-wrap gap-2">
    {details.buttons.map(({ label, run }) => <Button key={label} onClick={run}>{label}</Button>)}</div>}>
    <dl className="grid grid-cols-[minmax(80px,auto)_1fr] gap-x-4 gap-y-1.5">{details.values.filter(([, value]) => value).map(([name, value]) =>
      <div key={name} className="contents"><dt className="text-muted">{name}</dt><dd className="whitespace-pre-wrap wrap-anywhere">{value}</dd></div>)}</dl>
    {details.text && <pre className="solid mt-3 rounded-md p-3 font-mono text-[13px] whitespace-pre-wrap wrap-anywhere">{details.text}</pre>}
  </Modal>
}

function QuestionDialog({ question }: { question: Question }) {
  // nothing is done by a key which was pressed for something else
  const no = useRef<HTMLButtonElement>(null)
  return <Modal title="Please confirm" onClose={() => question.answer(false)} focus={no} footer={<>
    <Button ref={no} onClick={() => question.answer(false)}>Cancel</Button><Button look="primary" onClick={() => question.answer(true)}>Yes, go on</Button></>}>
    <p className="whitespace-pre-line wrap-anywhere">{question.text}</p></Modal>
}

type Props = { tell: Tools['tell'], go: Tools['go'], refresh: () => void, version: number, children: ReactNode }

/** Forms, details and questions, which every page can open. */
export function Frame({ tell, go, refresh, version, children }: Props) {
  const [form, setForm] = useState<Form | null>(null), [details, setDetails] = useState<Details | null>(null), [question, setQuestion] = useState<Question | null>(null)
  const tools = useMemo((): Tools => {
    const fail = (error: unknown) => tell(explain(error), true)
    const confirm = (text: string) => new Promise<boolean>(done => setQuestion({ text, answer: isFine => { setQuestion(null); done(isFine) } }))
    const openForm: Tools['openForm'] = async (kind, id = '', copied = false) => {
      try {
        const answer = await read<Form>(`/api/form/${kind}?${new URLSearchParams({ id: String(id), copy: copied ? '1' : '' })}`)
        setDetails(null)
        setForm({ ...answer, kind, id, copy: copied })
      } catch (error) {
        setDetails(null)
        fail(error)
      }
    }
    const act = async (path: string, body: Record<string, unknown>, text: string) => {
      setDetails(null)
      try {
        await post(path, body)
        tell(text)
        refresh()
      } catch (error) {
        fail(error)
      }
    }
    const openEntry: Tools['openEntry'] = (name, title) => act('/api/entry', { name }, `${title}: done, look at Nagstamon.`)
    const runButton = async (button: RowButton, id: unknown = '') => {
      const { label, value } = button
      if (button.do === 'form' || button.do === 'copy') return openForm(value, id, button.do === 'copy')
      if (button.do === 'text') {
        try {
          const { text } = await read<{ text: string }>(`/api/text?${new URLSearchParams({ kind: value, id: String(id) })}`)
          setDetails({ title: label, values: [], text, buttons: [] })
        } catch (error) {
          fail(error)
        }
        return
      }
      if (button.confirm && !await confirm(button.confirm)) return
      if (button.do === 'delete') await act('/api/delete', { kind: value, id }, 'Deleted.')
      else if (button.do === 'entry') await openEntry(value, label)
      else await act('/api/do', { do: button.do, id, value }, `${label}: done.`)
    }
    return { tell, go, refresh, version, confirm, showDetails: setDetails, openForm, openEntry, runButton }
  }, [tell, go, refresh, version])
  return <ToolsContext value={tools}>
    {children}
    {details && <DetailsDialog details={details} onClose={() => setDetails(null)} />}
    {form && <FormDialog form={form} tools={tools} onClose={() => setForm(null)} />}
    {question && <QuestionDialog question={question} />}
  </ToolsContext>
}
