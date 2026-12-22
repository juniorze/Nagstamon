import { createContext, useContext } from 'react'
import type { Confirm } from './api.ts'
import type { Page } from './route.ts'

export type RowButton = { do: string, label: string, value: string, confirm: string }
export type Details = { title: string, values: [string, string][], text: string, buttons: { label: string, run: () => void }[] }

/** What every page may need of the frame around it. */
export type Tools = {
  /** Good news go away by themselves, problems stay until they are closed. */
  tell: (text: string, isProblem?: boolean) => void,
  confirm: Confirm,
  showDetails: (details: Details | null) => void,
  openForm: (kind: string, id?: unknown, copied?: boolean) => void,
  openEntry: (name: string, title: string) => void,
  runButton: (button: RowButton, id?: unknown) => void,
  go: (page: Page) => void,
  /** Something was changed, everything on the screen is asked again. */
  refresh: () => void,
  version: number,
}
export const ToolsContext = createContext<Tools | null>(null)
export const useTools = () => useContext(ToolsContext)!
