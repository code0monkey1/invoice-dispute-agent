import { lazy, Suspense, useEffect } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout'
import LandingPage from './components/LandingPage'
import GoogleCallback from './pages/GoogleCallback'
import { useAuth } from './contexts/auth'
import { warmServer } from './hooks/warmServer'
import { whenIdle } from './whenIdle'

// Signed-in screens load on demand, so the landing page doesn't download them
// (the invoice generator alone carries a 1.5 MB PDF library).
const loadDashboard = () => import('./components/Dashboard')
const loadChatPanel = () => import('./components/ChatPanel')
const Dashboard = lazy(loadDashboard)
const ChatPanel = lazy(loadChatPanel)
const InvoiceGeneratorPage = lazy(() =>
  import('./components/invoice-generator/InvoiceGeneratorPage').then((m) => ({ default: m.InvoiceGeneratorPage })))

function Screen({ children }: { children: React.ReactNode }) {
  return (
    <Layout>
      <Suspense fallback={<p role="status" className="text-[16px] text-muted">Loading…</p>}>{children}</Suspense>
    </Layout>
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

  // Fetch the likely next screen, and wake the server, while the visitor reads.
  const signedIn = Boolean(user)
  useEffect(() => whenIdle(() => {
    if (!signedIn) warmServer()
    void (signedIn ? loadChatPanel() : loadDashboard()).catch(() => {})
  }), [signedIn])

  if (loading) return null

  return (
    <Routes>
      <Route path="/" element={
        user ? <Navigate to="/dashboard" replace /> : <LandingPage />
      } />
      <Route path="/auth/google/callback" element={<GoogleCallback />} />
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
