import { Button } from '../components/ui.tsx'
import { useTools } from '../tools.ts'
import { PageLayout } from './layout.tsx'

const ENTRIES: Record<string, string> = {
  refresh: 'Refresh', recheck: 'Recheck all', control_room: 'Control room', dashboard: 'Dashboard window',
  shift_panel: 'Shift panel window', save_position: 'Save position', fork: 'Fork on GitHub', about: 'About', exit: 'Exit',
}
const CONFIRM: Record<string, string> = {
  recheck: 'Every monitor checks all hosts and services of its alerts again. Go on?',
  exit: 'Nagstamon is closed. Nobody is told about alerts anymore, and this page stops working. Go on?',
}

export function MorePage({ entries }: { entries: string[] }) {
  const { runButton } = useTools()
  return <PageLayout title="More" note="These work in Nagstamon on this computer."><div className="flex flex-wrap gap-2">
    {Object.entries(ENTRIES).filter(([name]) => entries.includes(name)).map(([name, label]) =>
      <Button key={name} onClick={() => runButton({ do: 'entry', label, value: name, confirm: CONFIRM[name] ?? '' })}>{label}</Button>)}</div></PageLayout>
}
