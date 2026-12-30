import { lazy, Suspense, useEffect } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import LandingPage from './components/LandingPage'
import { useAuth } from './contexts/auth'
import { warmServer } from './hooks/warmServer'
import { whenIdle } from './whenIdle'

// Signed-in screens and OAuth callback load on demand, so the landing page
// downloads only what it needs to paint and hydrate.
const loadLayout = () => import('./components/Layout')
const loadDashboard = () => import('./components/Dashboard')
const loadChatPanel = () => import('./components/ChatPanel')
const Layout = lazy(loadLayout)
const GoogleCallback = lazy(() => import('./pages/GoogleCallback'))
const Dashboard = lazy(loadDashboard)
const ChatPanel = lazy(loadChatPanel)
const InvoiceGeneratorPage = lazy(() =>
  import('./components/invoice-generator/InvoiceGeneratorPage').then((m) => ({ default: m.InvoiceGeneratorPage })))

const loadingFallback = <p role="status" className="text-[16px] text-muted">Loading…</p>

function Screen({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={loadingFallback}>
      <Layout>
        <Suspense fallback={loadingFallback}>{children}</Suspense>
      </Layout>
    </Suspense>
  )
}

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) return null
  if (!user) return <Navigate to="/" replace />
  return <>{children}</>
}

function App() {
  const { user, loading } = useAuth()

  // Fetch the likely next screen, and wake the server, once load finishes and
  // the browser is idle.
  const signedIn = Boolean(user)
  useEffect(() => whenIdle(() => {
    if (!signedIn) {
      warmServer()
      void loadLayout().catch(() => {})
    }
    void (signedIn ? loadChatPanel() : loadDashboard()).catch(() => {})
  }), [signedIn])

  if (loading) return null

  return (
    <Routes>
      <Route path="/" element={
        user ? <Navigate to="/dashboard" replace /> : <LandingPage />
      } />
      <Route path="/auth/google/callback" element={
        <Suspense fallback={loadingFallback}><GoogleCallback /></Suspense>
      } />
      <Route path="/dashboard" element={
        <ProtectedRoute>
          <Screen><Dashboard /></Screen>
        </ProtectedRoute>
      } />
      <Route path="/invoice/:invoiceId" element={
        <ProtectedRoute>
          <Screen><ChatPanel /></Screen>
        </ProtectedRoute>
      } />
      <Route path="/generate-invoice" element={
        <ProtectedRoute>
          <Screen><InvoiceGeneratorPage /></Screen>
        </ProtectedRoute>
      } />
    </Routes>
  )
}

export default App
