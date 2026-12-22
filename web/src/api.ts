import { useEffect, useState } from 'react'
import type { Send } from './commands.ts'
import { post, read } from './feed.ts'

export const explain = (error: unknown) => error instanceof TypeError ? 'Nagstamon does not answer.' : (error as Error).message
export type Confirm = (question: string) => Promise<boolean>
export type Answer = { note?: string, copy?: string, file?: SavedFile, question?: string }
export type SavedFile = { name: string, text: string }

/** Null if the user did not confirm it. Nagstamon only goes on with exactly the text which was confirmed. */
export async function sendConfirmed(path: string, body: Record<string, unknown>, confirm: Confirm, send: Send = post): Promise<Answer | null> {
  const confirmed: string[] = []
  for (;;) {
    const answer = await send(path, { ...body, confirmed }) as Answer
    if (!answer.question) return answer
    if (!await confirm(answer.question)) return null
    confirmed.push(answer.question)
  }
}

export async function copyText(text: string, what: string) {
  try {
    await navigator.clipboard.writeText(text)
    return `${what} copied.`
  } catch {
    return 'The browser did not allow to copy it.'
  }
}

export function saveFile({ name, text }: SavedFile) {
  // with a mark at the beginning, without it Excel breaks accents
  const url = URL.createObjectURL(new Blob([name.endsWith('.csv') ? '\uFEFF' : '', text]))
  Object.assign(document.createElement('a'), { href: url, download: name }).click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
  return `${name} is in the downloads of the browser.`
}

/** Asks as long as the page is seen: again when the address or the version changes, and every few ms if wanted. */
export function useRead<T>(path: string | null, every = 0, version = 0) {
  const [state, setState] = useState<{ path: string | null, data: T | null, problem: string }>({ path: null, data: null, problem: '' })
  useEffect(() => {
    if (!path) return
    let isOver = false, timer: ReturnType<typeof setTimeout> | undefined
    const load = async () => {
      clearTimeout(timer)
      if (document.hidden) return
      try {
        const data = await read<T>(path)
        if (!isOver) setState({ path, data, problem: '' })
      } catch (error) {
        // what is known stays, together with the reason why it is old
        if (!isOver) setState(before => ({ path, data: before.path === path ? before.data : null, problem: explain(error) }))
      }
      clearTimeout(timer)
      if (!isOver && every) timer = setTimeout(load, every)
    }
    void load()
    document.addEventListener('visibilitychange', load)
    return () => {
      isOver = true
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', load)
    }
  }, [path, every, version])
  return state.path === path ? state : { path, data: null, problem: '' }
}
