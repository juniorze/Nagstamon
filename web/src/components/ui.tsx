import { useState, type ComponentProps, type ReactNode, type RefObject } from 'react'
import { Dialog, DropdownMenu, Popover, Tooltip } from 'radix-ui'
import { X } from 'lucide-react'

export function cn(...names: (string | false | undefined)[]) {
  return names.filter(Boolean).join(' ')
}

/** For onCloseAutoFocus of dialogs which are opened without a trigger: who uses the keyboard goes on where it was. */
export function useFocusBack() {
  const [before] = useState(() => {
    const element = document.activeElement
    // an entry of a menu is gone by then, its button is not
    return document.getElementById(element?.closest('[role=menu]')?.getAttribute('aria-labelledby') ?? '') ?? element
  })
  return (event: Event) => {
    event.preventDefault()
    // what was chosen in the dialog may have put it somewhere already
    if (document.activeElement !== document.body) return
    const target = before?.isConnected && before !== document.body ? before : document.querySelector('[role=grid]')
    if (target instanceof HTMLElement) target.focus()
  }
}

const BUTTONS = {
  normal: 'border-control hover:border-text aria-pressed:border-accent aria-pressed:bg-selected',
  primary: 'border-accent bg-accent font-semibold text-on-accent hover:opacity-90',
  quiet: 'border-transparent text-muted hover:text-text',
}

type ButtonProps = ComponentProps<'button'> & { look?: keyof typeof BUTTONS }

export function Button({ look = 'normal', className, ...more }: ButtonProps) {
  return <button type="button" {...more} className={cn('inline-flex min-h-7 items-center gap-2 rounded-md border px-3 py-0.5',
    'whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50', BUTTONS[look], className)} />
}

/** The name is told to screen readers and shown as a hint. */
export function IconButton({ name, children, ...more }: ButtonProps & { name: string }) {
  return <Hint text={name}><Button aria-label={name} {...more} className="px-1.5">{children}</Button></Hint>
}

export function Hint({ text, children }: { text: string, children: ReactNode }) {
  return <Tooltip.Root>
    <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
    <Tooltip.Portal>
      <Tooltip.Content sideOffset={6} className="z-50 max-w-80 rounded-md border border-line bg-raised px-2 py-1 text-[13px] text-text">
        {text}
      </Tooltip.Content>
    </Tooltip.Portal>
  </Tooltip.Root>
}

/** The control of the browser: the one of Radix writes styles which the policy of the page refuses. */
export function Choice({ label, options, ...more }: ComponentProps<'select'> & { label: string, options: Record<string, string> }) {
  return <label className="inline-flex items-center gap-2 text-muted">{label}
    <select {...more} className="h-7 rounded-md border border-control bg-raised px-1.5 text-text">
      {Object.entries(options).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
    </select>
  </label>
}

export function Menu({ trigger, items }: { trigger: ReactNode, items: { text: string, run: () => void }[] }) {
  // not modal: the list behind it stays readable and can be scrolled
  return <DropdownMenu.Root modal={false}>
    <DropdownMenu.Trigger asChild>{trigger}</DropdownMenu.Trigger>
    <DropdownMenu.Portal>
      <DropdownMenu.Content align="start" sideOffset={4} className="z-50 min-w-44 rounded-lg border border-line bg-raised p-1 text-text">
        {items.map(({ text, run }) => <DropdownMenu.Item key={text} onSelect={run}
          className="cursor-pointer rounded-md px-2.5 py-1 data-highlighted:bg-selected data-highlighted:outline-none">{text}</DropdownMenu.Item>)}
      </DropdownMenu.Content>
    </DropdownMenu.Portal>
  </DropdownMenu.Root>
}

/** Not modal, the list behind it stays readable. */
export function Panel({ trigger, title, children }: { trigger: ReactNode, title: string, children: ReactNode }) {
  return <Popover.Root>
    <Popover.Trigger asChild>{trigger}</Popover.Trigger>
    <Popover.Portal>
      <Popover.Content align="end" sideOffset={6} collisionPadding={10} aria-label={title}
        className="z-30 max-h-[80vh] w-72 overflow-auto rounded-xl border border-line bg-raised p-4 text-text">{children}</Popover.Content>
    </Popover.Portal>
  </Popover.Root>
}

export function Check({ children, ...more }: ComponentProps<'input'>) {
  return <label className="flex items-center gap-2"><input type="checkbox" {...more} className="size-4 accent-accent" />{children}</label>
}

type ModalProps = {
  title: string, note?: ReactNode, wide?: boolean, footer?: ReactNode, onClose: () => void, children?: ReactNode,
  /** Without it the first field or button gets the focus. */
  focus?: RefObject<HTMLElement | null>,
}

/** What is in it scrolls, its title and its buttons are always seen. */
export function Modal({ title, note, wide = false, footer, onClose, children, focus }: ModalProps) {
  const giveFocusBack = useFocusBack()
  return <Dialog.Root open onOpenChange={open => { if (!open) onClose() }}>
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-40 bg-background/70" />
      <Dialog.Content onCloseAutoFocus={giveFocusBack} aria-describedby={undefined} onOpenAutoFocus={event => { if (focus?.current) { event.preventDefault(); focus.current.focus() } }}
        className={cn('fixed top-1/2 left-1/2 z-50 flex max-h-[90vh] -translate-1/2 flex-col rounded-xl border border-line bg-raised text-text', wide ? 'w-[min(64rem,94vw)]' : 'w-[min(30rem,92vw)]')}>
        <div className="px-5 pt-5 pb-3"><Dialog.Title className="pr-10 text-[17px] font-semibold wrap-anywhere">{title}</Dialog.Title>
          {note && <p className="mt-1 text-muted wrap-anywhere">{note}</p>}</div>
        {children && <div className="relative min-h-0 overflow-auto px-5 pb-4">{children}</div>}
        {footer && <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
        <Button look="quiet" aria-label="Close" onClick={onClose} className="absolute top-4 right-4 px-1.5"><X size={16} aria-hidden /></Button>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
