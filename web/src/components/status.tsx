import type { ReactNode } from 'react'
import { Check, CircleAlert, CircleCheck, Inbox, LoaderCircle, TriangleAlert } from 'lucide-react'
import { getSeverity, type Severity } from '../severity.ts'
import { cn } from './ui.tsx'

// every severity has its own shape too, color alone does not reach everybody
const SHAPES: Record<Severity, string> = {
  critical: 'M4 0h6l4 4v6l-4 4H4L0 10V4z',
  high: 'M7 0l7 7-7 7-7-7z',
  warning: 'M7 1l7 12H0z',
  unknown: 'M7 0a7 7 0 100 14A7 7 0 007 0zm0 3a4 4 0 110 8 4 4 0 010-8z',
  information: 'M1 4h12v6H1z',
  ok: 'M7 3.5a3.5 3.5 0 100 7 3.5 3.5 0 000-7z',
}
export const TEXT: Record<Severity, string> = {
  critical: 'text-critical', high: 'text-high', warning: 'text-warning', unknown: 'text-unknown', information: 'text-information', ok: 'text-ok',
}

export function SeverityMark({ severity }: { severity: Severity }) {
  return <svg viewBox="0 0 14 14" width="11" height="11" aria-hidden className={cn('shrink-0', TEXT[severity])}>
    <path d={SHAPES[severity]} fill="currentColor" fillRule="evenodd" />
  </svg>
}

export function StatusBadge({ status, handled = false }: { status: string, handled?: boolean }) {
  const severity = getSeverity(status)
  return <span className={cn('inline-flex min-w-0 items-center gap-1.5 text-[12.5px]', TEXT[severity], !handled && 'font-semibold')}>
    <SeverityMark severity={severity} /><span className="truncate">{status}</span>
    {handled && <Check size={13} role="img" aria-label="handled" className="shrink-0" />}
  </span>
}

export type Connection = 'loading' | 'live' | 'reconnecting' | 'disconnected' | 'paused'
const CONNECTIONS: Record<Connection, [string, string]> = {
  loading: ['Connecting', 'border-2 border-muted'],
  live: ['Live', 'bg-ok'],
  reconnecting: ['Reconnecting', 'border-2 border-warning'],
  disconnected: ['Disconnected', 'border-2 border-critical'],
  paused: ['Paused', 'border-2 border-accent'],
}

/** Between the page and Nagstamon only. It tells nothing about the monitors. */
export function ConnectionStatus({ state, detail }: { state: Connection, detail: ReactNode }) {
  const [text, dot] = CONNECTIONS[state]
  return <span className="inline-flex items-center gap-2 whitespace-nowrap">
    <span aria-hidden className={cn('size-2.5 rounded-full', dot)} />{text}<span className="text-muted">{detail}</span>
  </span>
}

export function StaleNotice({ children }: { children: ReactNode }) {
  return <p className="flex items-center gap-2 text-warning"><TriangleAlert size={15} aria-hidden className="shrink-0" />{children}</p>
}

export function Kpi({ value, label, severity }: { value: number, label: string, severity?: Severity }) {
  return <span className="whitespace-nowrap"><b className={cn('mr-1.5 text-2xl leading-none font-semibold tabular-nums',
    severity && value > 0 && TEXT[severity])}>{value}</b><span className="text-muted">{label}</span></span>
}

const STATES = { loading: LoaderCircle, empty: Inbox, error: CircleAlert, done: CircleCheck }

export function StateMessage({ kind, title, children }: { kind: keyof typeof STATES, title: string, children?: ReactNode }) {
  const Icon = STATES[kind]
  return <div role={kind === 'error' ? 'alert' : 'status'} className="flex flex-col items-center gap-1 p-6 text-center">
    <Icon size={20} aria-hidden className={kind === 'error' ? 'text-critical' : 'text-muted'} />
    <b className="font-semibold">{title}</b><div className="text-muted">{children}</div>
  </div>
}
