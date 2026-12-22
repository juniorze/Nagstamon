import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Minus, Plus } from 'lucide-react'
import { getScale } from '../drawing.ts'
import { Button, IconButton } from './ui.tsx'

type Props = { title: string, extent: { width: number, height: number }, least: number, bar?: ReactNode,
  /** Places grow with the scale, texts keep their size. */
  children: (scale: number) => ReactNode }

/** A box which scrolls with the keyboard too, so everything in it can be reached without a mouse. */
export function Drawing({ title, extent, least, bar, children }: Props) {
  const box = useRef<HTMLDivElement>(null), [place, setPlace] = useState(0), [chosen, setChosen] = useState<number | null>(null)
  useEffect(() => {
    // what is within the border, without a jump when the scroll bar comes
    const observer = new ResizeObserver(([entry]) => setPlace(entry!.contentRect.width))
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])
  const scale = getScale(chosen, place, extent.width, least)
  const zoom = (factor: number) => setChosen(Math.min(4, Math.max(least, scale * factor)))
  return <>
    <div className="mb-2 flex flex-wrap items-center gap-2">{bar}
      <span className="ml-auto flex items-center gap-1.5">
        <IconButton name="Smaller" disabled={scale <= least} onClick={() => zoom(0.8)}><Minus size={16} aria-hidden /></IconButton>
        <span className="w-11 text-center text-muted tabular-nums">{Math.round(scale * 100)} %</span>
        <IconButton name="Larger" disabled={scale >= 4} onClick={() => zoom(1.25)}><Plus size={16} aria-hidden /></IconButton>
        <Button disabled={chosen === null} onClick={() => setChosen(null)}>Fit</Button></span></div>
    <div ref={box} role="region" aria-label={title} tabIndex={0} className="solid relative max-h-[70vh] shrink-0 overflow-auto rounded-lg [scrollbar-gutter:stable]">
      {place > 0 && <div className="relative" style={{ width: extent.width * scale, height: extent.height * scale }}>{children(scale)}</div>}
    </div></>
}
