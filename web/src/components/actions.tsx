import { Ellipsis } from 'lucide-react'
import { COMMANDS, NOTES, type Action } from '../commands.ts'
import { Button, Menu } from './ui.tsx'

/** Every one of them opens a dialog first, nothing happens by a single click. */
export function Actions({ run, primary = false }: { run: (name: Action) => void, primary?: boolean }) {
  const names = Object.keys(COMMANDS) as Action[], notes = Object.keys(NOTES) as (keyof typeof NOTES)[]
  return <div className="flex flex-wrap gap-2">
    {names.map((name, index) => <Button key={name} look={primary && !index ? 'primary' : 'normal'} onClick={() => run(name)}>{COMMANDS[name as keyof typeof COMMANDS][0]}...</Button>)}
    <Button onClick={() => run('take')}>{NOTES.take[0]}...</Button>
    <Menu trigger={<Button aria-label="More actions" className="px-1.5"><Ellipsis size={16} aria-hidden /></Button>}
      items={notes.filter(name => name !== 'take').map(name => ({ text: `${NOTES[name][0]}...`, run: () => run(name) }))} />
  </div>
}
