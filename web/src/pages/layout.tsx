import type { ReactNode } from 'react'
import { StaleNotice } from '../components/status.tsx'

/** Everything which is not the list of alerts: the title and what may be chosen stay, the rest scrolls. */
export function PageLayout({ title, bar, note, problem, children }: { title: string, bar?: ReactNode, note?: string, problem?: string, children?: ReactNode }) {
  return <>
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-2.5"><h1 className="text-[17px] font-semibold">{title}</h1>{bar}</div>
    <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-auto p-4">
      {problem && <StaleNotice>{problem}</StaleNotice>}
      {note && <p role="status" className="max-w-[90ch] text-muted">{note}</p>}
      {children}
    </div></>
}
export const MONITORS = (names: string[]) => Object.fromEntries([['', 'All'], ...names.map(name => [name, name])])
