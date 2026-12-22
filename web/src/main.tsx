import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Tooltip } from 'radix-ui'
import { App } from './app.tsx'
import { signIn } from './feed.ts'
import { getKeyOf } from './route.ts'
import './styles.css'

const key = getKeyOf(location.hash)
if (key) {
  // it has nothing to do in the history of the browser
  history.replaceState(null, '', '#alerts')
  // when it fails the page tells it
  await signIn(key).catch(() => {})
}

createRoot(document.getElementById('root')!).render(<StrictMode><Tooltip.Provider delayDuration={400}><App /></Tooltip.Provider></StrictMode>)
