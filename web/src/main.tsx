import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Tooltip } from 'radix-ui'
import { App } from './app.tsx'
import './styles.css'

createRoot(document.getElementById('root')!).render(<StrictMode><Tooltip.Provider delayDuration={400}><App /></Tooltip.Provider></StrictMode>)
