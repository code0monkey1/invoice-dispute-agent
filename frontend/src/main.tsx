import { StrictMode } from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'
import { AuthProvider } from './contexts/AuthContext'
import { DeferredAnalytics } from './components/DeferredAnalytics'
import App from './App'
import { CACHE_MAX_AGE, cacheBuster, persister, queryClient, shouldPersistQuery } from './queryClient'
import { reloadOnMissingChunk } from './reloadOnMissingChunk'
import './index.css'

reloadOnMissingChunk()

const app = (
  <StrictMode>
    {/* Restores the cache saved on this device before any query runs, then
        refreshes stale entries in the background. */}
    <PersistQueryClientProvider
      client={queryClient}
      persistOptions={{
        persister,
        maxAge: CACHE_MAX_AGE,
        buster: cacheBuster(),
        dehydrateOptions: { shouldDehydrateQuery: shouldPersistQuery },
      }}
    >
      <BrowserRouter>
        <AuthProvider>
          <App />
          <DeferredAnalytics />
        </AuthProvider>
      </BrowserRouter>
      {import.meta.env.DEV && <ReactQueryDevtools buttonPosition="bottom-left" />}
    </PersistQueryClientProvider>
  </StrictMode>
)

const root = document.getElementById('root')!
const html = document.documentElement
// The prerendered landing page shows the first step of its animation; reduced
// motion shows every step, so that visit renders afresh.
const canHydrate = root.firstElementChild !== null
  && !html.classList.contains('not-landing')
  && !window.matchMedia('(prefers-reduced-motion: reduce)').matches

if (canHydrate) {
  hydrateRoot(root, app)
} else {
  root.replaceChildren()
  html.classList.remove('not-landing')
  createRoot(root).render(app)
}
