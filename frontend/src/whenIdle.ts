/** Runs *task* once the browser has nothing better to do. Returns a cancel function. */
export function whenIdle(task: () => void): () => void {
  // Safari has no requestIdleCallback.
  if (typeof window.requestIdleCallback !== 'function') {
    const timer = setTimeout(task, 1000)
    return () => clearTimeout(timer)
  }
  const handle = window.requestIdleCallback(task, { timeout: 3000 })
  return () => window.cancelIdleCallback(handle)
}
