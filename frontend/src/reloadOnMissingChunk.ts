const KEY = 'invoicechaser_chunk_reload'
const RETRY_AFTER_MS = 60_000

/** A deploy deletes the previous build's files, so a tab opened before it can't
 *  load the next screen. Reload once to pick up the new build. */
export function reloadOnMissingChunk(reload: () => void = () => window.location.reload()) {
  window.addEventListener('vite:preloadError', () => {
    if (!navigator.onLine) return
    try {
      const last = Number(sessionStorage.getItem(KEY) ?? 0)
      if (Date.now() - last < RETRY_AFTER_MS) return
      sessionStorage.setItem(KEY, String(Date.now()))
    } catch {
      return // Without storage we can't tell a first try from a reload loop.
    }
    reload()
  })
}
