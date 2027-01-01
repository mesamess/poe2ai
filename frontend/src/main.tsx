import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { Root } from './Root'
import { STATIC } from './staticApi'

createRoot(document.getElementById('root')!).render(<StrictMode><Root /></StrictMode>)

// Hosted page only: anonymous visit counts via GoatCounter (no cookies, no personal data; dashboard at
// mesamess.goatcounter.com). The local app never reports anything.
if (STATIC && import.meta.env.PROD) {
  const s = document.createElement('script')
  s.async = true
  s.src = 'https://gc.zgo.at/count.js'
  s.dataset.goatcounter = 'https://mesamess.goatcounter.com/count'
  document.head.appendChild(s)
}

// Installable app (PWA): register the service worker in production builds only (dev keeps plain reloads)
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`, { scope: import.meta.env.BASE_URL }).catch(() => {})
  })
}
