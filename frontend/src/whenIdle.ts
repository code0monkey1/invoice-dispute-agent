/**
 * Runs *task* after the page finishes loading and the browser is idle.
 * Returns a cancel function.
 */
export function whenIdle(task: () => void): () => void {
  let cancelled = false
  let cancelIdle: (() => void) | null = null

  const schedule = () => {
    if (cancelled) return
    // Safari has no requestIdleCallback.
    if (typeof window.requestIdleCallback !== 'function') {
      const timer = setTimeout(task, 1000)
      cancelIdle = () => clearTimeout(timer)
      return
    }
    const handle = window.requestIdleCallback(task, { timeout: 3000 })
    cancelIdle = () => window.cancelIdleCallback(handle)
  }

  if (typeof document === 'undefined' || document.readyState === 'complete') {
    schedule()
    return () => {
      cancelled = true
      cancelIdle?.()
    }
  }

  const onLoad = () => schedule()
  window.addEventListener('load', onLoad, { once: true })
  return () => {
    cancelled = true
    window.removeEventListener('load', onLoad)
    cancelIdle?.()
  }
}
