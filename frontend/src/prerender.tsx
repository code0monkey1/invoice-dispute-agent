import { StrictMode } from 'react'
import { renderToString } from 'react-dom/server'
import { StaticRouter } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from './contexts/AuthContext'
import App from './App'
import { createQueryClient } from './queryClient'

/** The signed-out landing page as HTML. Must match what main.tsx first renders at "/". */
export function renderLanding(): string {
  const queryClient = createQueryClient()
  const html = renderToString(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <StaticRouter location="/">
          <AuthProvider>
            <App />
          </AuthProvider>
        </StaticRouter>
      </QueryClientProvider>
    </StrictMode>,
  )
  queryClient.clear() // its day-long cleanup timers would keep the build running
  return html
}
