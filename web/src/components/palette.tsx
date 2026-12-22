import { useMemo, useState } from 'react'
import { Command } from 'cmdk'
import { Dialog } from 'radix-ui'
import { fits, getKey, type Alert } from '../model.ts'
import { StatusBadge } from './status.tsx'
import { useFocusBack } from './ui.tsx'

const MAX_ALERTS = 30
export type Entry = { group: string, text: string, run: () => void }
type Props = { alerts: Alert[], entries: Entry[], onAlert: (alert: Alert) => void, onClose: () => void }

export function Palette({ alerts, entries, onAlert, onClose }: Props) {
  const [text, setText] = useState('')
  const words = useMemo(() => text.toLowerCase().split(/\s+/).filter(Boolean), [text])
  const found = useMemo(() => words.length ? alerts.filter(alert => fits([alert.host, alert.service, alert.status, alert.monitor], words)) : [], [alerts, words])
  const groups = Map.groupBy(entries.filter(entry => fits([entry.group, entry.text], words)), entry => entry.group)
  const item = 'flex min-h-8 cursor-pointer items-center gap-3 rounded-md px-2.5 py-1 data-[selected=true]:bg-selected'
  // closed first, so the focus goes to where the entry puts it
  const go = (method: () => void) => () => { onClose(); setTimeout(method) }
  const giveFocusBack = useFocusBack()
  return <Dialog.Root open onOpenChange={open => { if (!open) onClose() }}>
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-40 bg-background/70" />
      <Dialog.Content onCloseAutoFocus={giveFocusBack} aria-describedby={undefined} className="fixed top-[12vh] left-1/2 z-50 w-[min(40rem,94vw)] -translate-x-1/2 rounded-xl border border-line bg-raised text-text">
        <Dialog.Title className="sr-only">Search alerts, pages and settings</Dialog.Title>
        <Command shouldFilter={false} loop label="Search alerts, pages and settings">
          <Command.Input value={text} onValueChange={setText} placeholder="Host, service, page or setting"
            className="w-full rounded-t-xl border-b border-line bg-transparent px-4 py-3 text-[15px] -outline-offset-2 placeholder:text-muted" />
          <Command.List className="max-h-[56vh] overflow-auto p-2 [&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[12.5px]
            [&_[cmdk-group-heading]]:text-muted">
            <Command.Empty className="p-4 text-center text-muted">Nothing fits to it.</Command.Empty>
            {found.length > 0 && <Command.Group heading={found.length > MAX_ALERTS ? `Alerts, the first ${MAX_ALERTS} of ${found.length}` : 'Alerts'}>
              {found.slice(0, MAX_ALERTS).map(alert => <Command.Item key={getKey(alert)} value={getKey(alert)} onSelect={go(() => onAlert(alert))} className={item}>
                <span className="w-28 shrink-0"><StatusBadge status={alert.status} handled={alert.handled} /></span>
                <span className="truncate"><b className="font-semibold">{alert.host}</b> {alert.service}</span>
                <span className="ml-auto shrink-0 text-muted">{alert.monitor}</span></Command.Item>)}
            </Command.Group>}
            {[...groups].map(([name, members]) => <Command.Group key={name} heading={name}>
              {members.map(entry => <Command.Item key={entry.text} value={`${name} ${entry.text}`} onSelect={go(entry.run)} className={item}>{entry.text}</Command.Item>)}
            </Command.Group>)}
          </Command.List>
        </Command>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
