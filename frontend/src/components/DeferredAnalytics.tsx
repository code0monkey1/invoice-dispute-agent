import { lazy, Suspense, useEffect, useState } from 'react'
import { whenIdle } from '../whenIdle'

const LazyAnalytics = lazy(() =>
  import('@vercel/analytics/react').then((m) => ({ default: m.Analytics })),
)

/** Loads Vercel Analytics only after page load + idle so it never blocks load or hydration. */
export function DeferredAnalytics() {
  const [ready, setReady] = useState(false)
  useEffect(() => whenIdle(() => setReady(true)), [])
  if (!ready) return null
  return (
    <Suspense fallback={null}>
      <LazyAnalytics />
    </Suspense>
  )
}
