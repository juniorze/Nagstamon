import { useRead } from '../api.ts'
import { DataTable, Section, type Table } from '../components/data-table.tsx'
import { Button } from '../components/ui.tsx'
import { post } from '../feed.ts'
import { LISTINGS, PAGES, type Page } from '../route.ts'
import { useTools, type RowButton } from '../tools.ts'
import { MapDrawing, SystemDrawing } from './drawings.tsx'
import { PageLayout } from './layout.tsx'

type Listing = { note: string, new?: RowButton[], tables: Table[] }
const EVERY = 5000

/** Pages which are only a note, some buttons and tables: web_pages.py tells what is in them. */
export function ListingPage({ page }: { page: Page }) {
  const { runButton, openEntry, version } = useTools()
  const { data, problem } = useRead<Listing>(`/api/page/${page}`, EVERY, version)
  const title = PAGES.find(({ id }) => id === page)!.name, entry = LISTINGS[page]
  return <PageLayout title={title} note={data?.note ?? (problem ? '' : 'Reading...')} problem={problem && `This is not up to date: ${problem}`} bar={<>
    {data?.new?.map(button => <Button key={button.label} look={button === data.new![0] ? 'primary' : 'normal'} onClick={() => runButton(button)}>{button.label}</Button>)}
    {entry && <Button look="quiet" className="ml-auto" onClick={() => openEntry(entry, title)}>Open the window</Button>}</>}>
    {page === 'systems' && data && <SystemDrawing />}
    {page === 'maps' && !!data?.tables[0]?.rows.length && <MapDrawing names={data.tables[0].rows.map(row => row[0]!)} />}
    {data?.tables.map((table, index) => <Section key={index} title={table.title}>
      <DataTable table={table} onShown={page === 'incidents' ? seen : undefined} /></Section>)}
  </PageLayout>
}

/** Nothing is lost if it can not be told, the incident is only still marked as new. */
function seen(id: unknown) {
  post('/api/do', { do: 'incident_seen', id }).catch(() => {})
}
