import type { Density } from './density.ts'
import type { Sorting } from './model.ts'

/** What Nagstamon keeps for the next time (web_view.py), without what is as usual. Never searches or filters: they would hide alerts. */
export type View = { theme?: 'dark' | 'light' | 'night' | 'contrast', density?: Density, reduced?: boolean, columns?: string[], sorting?: Sorting, group?: string }

export function makeView(now: Required<View>, usual: Required<View>): View {
  return Object.fromEntries(Object.entries(now).filter(([name, value]) => JSON.stringify(value) !== JSON.stringify(usual[name as keyof View])))
}
