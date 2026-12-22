import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Tooltip } from 'radix-ui'
import { Sample } from './sample.tsx'
import './styles.css'

createRoot(document.getElementById('root')!).render(<StrictMode><Tooltip.Provider delayDuration={400}><Sample /></Tooltip.Provider></StrictMode>)
