import { useMemo, useState, type ReactNode } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { STATES } from '../model.ts'
import { useTools, type RowButton } from '../tools.ts'
import { getParents, getPaths, isShown } from '../tree.ts'
import { StatusBadge } from './status.tsx'
import { Button, cn } from './ui.tsx'

/** As make_table() of web_pages.py tells it: the lists beside the rows have one entry for every row. */
export type Table = { title: string, headers: string[], rows: string[][], ids?: unknown[], details?: string[], buttons?: RowButton[][], indents?: number[] }
const isState = (text: string) => STATES.includes(text)

export function Section({ title, children }: { title: string, children: ReactNode }) {
  return <section className="min-w-0 shrink-0"><h2 className="mb-1.5 text-[15px] font-semibold">{title}</h2>{children}</section>
}

type Props = { table: Table, empty?: string,
  /** Instead of what the table itself knows about the row. */
  onOpen?: (index: number) => void, onShown?: (id: unknown) => void }

export function DataTable({ table, onOpen, onShown, empty = 'Nothing.' }: Props) {
  const { runButton, showDetails } = useTools()
  const [closed, setClosed] = useState<ReadonlySet<string>>(new Set())
  const tree = useMemo(() => table.indents && { paths: getPaths(table.rows.map(cells => cells.slice(0, 2).join('\n')), table.indents), parents: getParents(table.indents) }, [table])
  const toggle = (path: string) => setClosed(before => { const after = new Set(before); if (!after.delete(path)) after.add(path); return after })
  const show = (index: number, buttons: RowButton[]) => {
    const cells = table.rows[index]!, id = table.ids?.[index]
    onShown?.(id)
    showDetails({
      title: `${table.title}: ${cells[0] || '-'}`, values: table.headers.slice(1).map((name, column) => [name, cells[column + 1] ?? '']), text: table.details?.[index] ?? '',
      buttons: buttons.map(button => ({ label: button.label, run: () => runButton(button, id) })),
    })
  }
  return <>{tree && tree.parents.some(Boolean) && <div className="mb-2 flex gap-2"><Button disabled={!closed.size} onClick={() => setClosed(new Set())}>Open all</Button>
    <Button onClick={() => setClosed(new Set(tree.paths.filter((_, index) => tree.parents[index])))}>Close all</Button></div>}
  <div className="solid relative shrink-0 overflow-x-auto rounded-lg" role="region" aria-label={table.title} tabIndex={0}><table className="w-full border-collapse text-left text-[13px]">
    <thead><tr className="bg-raised text-[12.5px] text-muted">{table.headers.map((name, index) => <th key={index} scope="col" className="px-3 py-1.5 font-normal whitespace-nowrap">{name}</th>)}
      {table.buttons && <th><span className="sr-only">Actions</span></th>}</tr></thead>
    <tbody>{table.rows.map((cells, index) => {
      const path = tree?.paths[index]
      if (path !== undefined && !isShown(path, closed)) return null
      const id = table.ids?.[index], buttons = table.buttons?.[index] ?? []
      // many buttons have their place in the details
      const isInside = buttons.length < 2, open = onOpen ?? (table.details || !isInside ? () => show(index, isInside ? [] : buttons) : null)
      return <tr key={id === undefined ? index : JSON.stringify(id)} className="border-t border-line hover:bg-raised">
        {cells.map((text, column) => <td key={column} className="px-3 py-1.5 align-top">
          {column === 0 ? <span className="flex" style={{ paddingLeft: Math.min(table.indents?.[index] ?? 0, 5) * 20 }}>
            {tree && path !== undefined && (tree.parents[index] ? <button type="button" aria-expanded={!closed.has(path)} aria-label={`What is below ${text}`} onClick={() => toggle(path)} className="-my-0.5 grid size-6 shrink-0 place-items-center text-muted hover:text-text">
              {closed.has(path) ? <ChevronRight size={15} aria-hidden /> : <ChevronDown size={15} aria-hidden />}</button> : <span className="w-6 shrink-0" />)}
            {open ? <button type="button" onClick={() => open(index)} className={cn('text-left font-semibold text-accent underline-offset-2 hover:underline', text.length > 40 ? 'wrap-anywhere' : 'whitespace-nowrap')}>{text || '-'}</button>
              : <span className="font-semibold wrap-anywhere">{isState(text) ? <StatusBadge status={text} /> : text}</span>}</span>
            : isState(text) ? <StatusBadge status={text} /> : <span className={text.length > 24 ? 'line-clamp-4 min-w-40 wrap-break-word' : 'whitespace-nowrap'} title={text.length > 80 ? text : undefined}>{text}</span>}</td>)}
        {table.buttons && <td className="w-px px-3 py-1 whitespace-nowrap">{isInside && buttons.map(button => <Button key={button.label} onClick={() => runButton(button, id)}>{button.label}</Button>)}</td>}
      </tr>
    })}
      {!table.rows.length && <tr><td colSpan={table.headers.length + 1} className="px-3 py-3 text-muted">{empty}</td></tr>}</tbody></table></div></>
}
