import { useEffect, useRef, useState } from 'react'
import { useRead } from '../api.ts'
import { DataTable, Section } from '../components/data-table.tsx'
import { Drawing } from '../components/drawing.tsx'
import { SeverityMark, StaleNotice, TEXT } from '../components/status.tsx'
import { Button, Choice, cn } from '../components/ui.tsx'
import { getExtent, makeEdge } from '../drawing.ts'
import { readPicture } from '../feed.ts'
import type { Severity } from '../severity.ts'
import { useTools } from '../tools.ts'

const EVERY = 5000

// --- systems

type Node = { name: string, environment: string, missing: boolean, state: string, x: number, y: number }
type Edge = { from: string, to: string, verified: boolean, circle: boolean, source: string }
type Systems = { choices: [string, string][], nodes: Record<string, Node>, edges: Edge[] }
const CARD = { width: 168, height: 46 }, STEP = { x: 200, y: 104 }, EDGE = 24
const SYSTEM_STATES: Record<string, Severity> = { 'not working': 'critical', 'has alerts': 'warning', 'not in the catalog': 'unknown' }

/** Who needs something stands above it. The state is only the one of the own alerts. */
export function SystemDrawing() {
  const { version } = useTools(), [around, setAround] = useState('')
  const { data, problem } = useRead<Systems>(`/api/systems?${new URLSearchParams({ around })}`, EVERY, version)
  // the choices stay while the next drawing is read
  const [choices, setChoices] = useState<[string, string][]>([['', 'All systems']])
  useEffect(() => { if (data) setChoices(data.choices) }, [data])
  if (data && !Object.keys(data.nodes).length) return null
  const nodes = data?.nodes ?? {}, places = Object.values(nodes)
  const place = ({ x, y }: Node, scale = 1) => ({ x: (EDGE + x * STEP.x) * scale, y: (EDGE + y * STEP.y) * scale })
  const extent = { width: Math.max(1, ...places.map(({ x }) => x + 1)) * STEP.x + EDGE, height: Math.max(1, ...places.map(({ y }) => y + 1)) * STEP.y - 10 }
  const needs = (id: string) => data!.edges.filter(({ from }) => from === id).map(({ to }) => nodes[to]!.name).join(', ')
  return <Section title="What needs what">
    {problem && <StaleNotice>This drawing is not up to date: {problem}</StaleNotice>}
    <Drawing title="Systems and what they need" extent={extent} least={0.65} bar={<><Choice label="Show" value={around} options={Object.fromEntries(choices)} onChange={event => setAround(event.target.value)} />
      {around && <Button onClick={() => setAround('')}>All systems</Button>}</>}>
      {scale => <>
        <svg aria-hidden width="100%" height="100%" className="absolute inset-0 text-control"><defs><marker id="needs" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L8 4L0 8z" fill="currentColor" /></marker></defs>
          {data?.edges.map(({ from, to, verified }) => <path key={`${from} ${to}`} d={makeEdge(place(nodes[from]!, scale), place(nodes[to]!, scale), CARD.width * scale, CARD.height, places.map(node => place(node, scale)))}
            fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray={verified ? undefined : '5 4'} markerEnd="url(#needs)" />)}</svg>
        {Object.entries(nodes).map(([id, node]) => {
          const { x, y } = place(node, scale), severity = SYSTEM_STATES[node.state], isCenter = around === `system:${id}`
          const text = [node.name, node.environment, node.state || 'no alerts', needs(id) && `needs ${needs(id)}`].filter(Boolean).join(', ')
          return <button key={id} type="button" disabled={node.missing} aria-pressed={isCenter} aria-label={text} title={text} onClick={() => setAround(isCenter ? '' : `system:${id}`)}
            style={{ left: x, top: y, width: CARD.width * scale, height: CARD.height }}
            className={cn('absolute flex flex-col justify-center rounded-md border bg-raised px-2.5 text-left leading-tight hover:border-text aria-pressed:border-accent aria-pressed:bg-selected', node.missing ? 'border-dashed border-control' : 'border-control')}>
            <span className="w-full truncate font-semibold">{node.name}</span>
            <span className={cn('flex w-full items-center gap-1.5 text-[12.5px]', severity ? TEXT[severity] : 'text-muted')}>{severity && <SeverityMark severity={severity} />}<span className="truncate">{node.state || node.environment || 'no alerts'}</span></span></button>
        })}</>}
    </Drawing>
    <p className="mt-1.5 max-w-[90ch] text-muted">Arrows point to what a system needs, dashed ones are only suggested. The state is the one of its own alerts, a dependency is no proof of a cause. Choose a system to see what is around it.
      {data?.edges.some(({ circle }) => circle) && ' Some systems need each other in a circle.'}</p>
    {!!data?.edges.length && <details className="mt-1.5"><summary className="w-fit text-accent">As a table</summary><div className="mt-1.5"><DataTable table={{
      title: 'Connections', headers: ['System', 'Needs', 'Kind', 'State of what it needs'], rows: data.edges.map(({ from, to, verified, circle, source }) =>
        [nodes[from]!.name, nodes[to]!.name, [verified ? source || 'verified' : 'suggested', circle && 'circle'].filter(Boolean).join(', '), nodes[to]!.state || 'no alerts']),
    }} /></div></details>}
  </Section>
}

// --- maps

type Element = { kind: string, state: string, alerts: string[], name?: string, service?: string, text?: string, linked_from?: string, x?: number, y?: number, points?: [number, number][] }
type Picture = { kind: string, width: number, height: number }
type MapData = { name: string, alias: string, elements: Element[], unsupported: string[], picture: Picture | null }
const MAP_STATES: Record<string, Severity> = { down: 'critical', problem: 'warning', ok: 'ok', missing: 'unknown', circle: 'unknown', unknown: 'unknown' }
const TELL: Record<string, string> = { ok: 'nothing reported', missing: 'this map is not imported', circle: 'maps which lead to each other', unknown: 'the monitors do not tell who belongs to it' }
const getName = ({ name = '', service }: Element) => service ? `${name} / ${service}` : name

/** Asked by script and painted, so the page needs neither a weaker policy nor a weaker check of who asks. */
function Background({ map, picture }: { map: string, picture: Picture }) {
  const canvas = useRef<HTMLCanvasElement>(null), [problem, setProblem] = useState(''), { kind, width, height } = picture
  useEffect(() => {
    let isOver = false
    readPicture(`/api/map/picture?${new URLSearchParams({ name: map })}`, kind).then(createImageBitmap).then(image => {
      if (!isOver) canvas.current?.getContext('2d')?.drawImage(image, 0, 0)
      image.close()
    }).catch(() => { if (!isOver) setProblem('The picture of this map can not be shown.') })
    return () => { isOver = true }
  }, [map, kind, width, height])
  return <><canvas ref={canvas} aria-hidden width={width} height={height} className="absolute inset-0 h-full w-full" />{problem && <p className="absolute top-2 left-2 rounded-md bg-surface px-2 text-warning">{problem}</p>}</>
}

export function MapDrawing({ names }: { names: string[] }) {
  const { version, showDetails } = useTools(), [path, setPath] = useState<string[]>([])
  // a map may be removed meanwhile
  const name = names.includes(path.at(-1) ?? '') ? path.at(-1)! : names[0]!
  const { data, problem } = useRead<MapData>(`/api/map?${new URLSearchParams({ name })}`, EVERY, version)
  const elements = data?.elements ?? [], marks = elements.filter(({ state }) => state), extent = getExtent(data?.picture ?? null, elements)
  const open = (element: Element) => {
    if (element.kind === 'map' && names.includes(element.name!)) return setPath([...(path.length ? path : [name]), element.name!])
    showDetails({ title: getName(element), text: element.alerts.join('\n') || 'No alert is reported for it.', buttons: [], values: [['Kind', element.kind], ['State', TELL[element.state] ?? element.state],
      ...element.linked_from ? [['Linked by hand, in the NagVis file', element.linked_from] as [string, string]] : []] })
  }
  return <Section title={data?.alias || name}>
    {problem && <StaleNotice>This map is not up to date: {problem}</StaleNotice>}
    <Drawing key={name} title={`Map ${name}`} extent={extent} least={0.1} bar={<><Choice label="Map" value={name} options={Object.fromEntries(names.map(name => [name, name]))} onChange={event => setPath([event.target.value])} />
      {path.length > 1 && <><Button onClick={() => setPath(path.slice(0, -1))}>Back</Button><span className="text-muted wrap-anywhere">{path.join(' > ')}</span></>}</>}>
      {scale => <>
        {data?.picture && <div className="absolute top-0 left-0" style={{ width: data.picture.width * scale, height: data.picture.height * scale }}><Background map={name} picture={data.picture} /></div>}
        <svg aria-hidden viewBox={`0 0 ${extent.width} ${extent.height}`} width="100%" height="100%" className="absolute inset-0 text-text">
          {elements.map(({ points }, index) => points && <polyline key={index} points={points.join(' ')} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" />)}</svg>
        {elements.map((element, index) => {
          if (element.x === undefined) return null
          const style = { left: element.x * scale, top: element.y! * scale }
          if (!element.state) return <span key={index} style={style} className="absolute max-w-64 rounded-sm bg-surface px-1 text-[12.5px] wrap-anywhere">{element.text}</span>
          const severity = MAP_STATES[element.state] ?? 'unknown', text = `${element.kind} ${getName(element)}: ${TELL[element.state] ?? element.state}`
          return <button key={index} type="button" style={style} title={text} aria-label={text} onClick={() => open(element)}
            className="absolute flex min-h-6 max-w-56 items-center gap-1.5 rounded-md border border-control bg-surface px-1.5 text-[12.5px] hover:z-10 hover:border-text focus:z-10">
            <SeverityMark severity={severity} /><span className={cn('truncate', element.state === 'down' && 'font-semibold')}>{getName(element)}</span></button>
        })}</>}
    </Drawing>
    {!!data?.unsupported.length && <p className="mt-1.5 text-muted">Not drawn: {data.unsupported.join(', ')}.</p>}
    {!!marks.length && <details className="mt-1.5"><summary className="w-fit text-accent">As a table</summary><div className="mt-1.5"><DataTable onOpen={index => open(marks[index]!)} table={{
      title: `Elements of ${name}`, headers: ['Element', 'Kind', 'State'], rows: marks.map(element => [getName(element), element.kind, TELL[element.state] ?? element.state]) }} /></div></details>}
  </Section>
}
