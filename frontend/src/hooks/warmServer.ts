import { api } from '../api'

let warmed = false

/** The API sleeps when unused and takes seconds to wake. Start it while the
 *  visitor reads the landing page, so sign-in and the demo answer quickly. */
export function warmServer() {
  if (warmed) return
  warmed = true
  api.wake().catch(() => { /* only a head start; real requests report errors */ })
}
