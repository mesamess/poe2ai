import { lazy, Suspense, useEffect, useState } from 'react'
import App from './App'

// the phone layout is a separate bundle chunk, so desktop users don't download it (and vice versa for its CSS)
const MobileApp = lazy(() => import('./mobile/MobileApp').then(m => ({ default: m.MobileApp })).catch(err => {
  // after a new deploy an old cached index.html can point at a chunk that no longer exists: reload once
  if (!sessionStorage.getItem('chunkReload')) { sessionStorage.setItem('chunkReload', '1'); location.reload() }
  throw err
}))

type Mode = 'mobile' | 'desktop'
const KEY = 'viewMode'
const NARROW = '(max-width: 760px)'

/** Phones get the mobile layout automatically; either view can be chosen explicitly (remembered), or via ?view=mobile|desktop. */
function useViewMode(): [Mode, boolean, (m: Mode) => void] {
  const fromUrl = new URLSearchParams(location.search).get('view')
  const [pref, setPref] = useState<Mode | null>(() =>
    fromUrl === 'mobile' || fromUrl === 'desktop' ? fromUrl : (localStorage.getItem(KEY) as Mode | null))
  const [narrow, setNarrow] = useState(() => matchMedia(NARROW).matches)
  useEffect(() => {
    const mq = matchMedia(NARROW)
    const on = () => setNarrow(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  const set = (m: Mode) => {
    localStorage.setItem(KEY, m); setPref(m)
    const u = new URL(location.href); u.searchParams.delete('view'); history.replaceState(null, '', u)
    window.scrollTo(0, 0)
  }
  return [pref ?? (narrow ? 'mobile' : 'desktop'), narrow, set]
}

export function Root() {
  const [mode, narrow, setMode] = useViewMode()
  if (mode === 'mobile') {
    return <Suspense fallback={<div className="muted pad">Loading…</div>}><MobileApp onDesktop={() => setMode('desktop')} /></Suspense>
  }
  return <App onMobile={narrow || localStorage.getItem(KEY) ? () => setMode('mobile') : undefined} />
}
